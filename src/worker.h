// Included after benchmark.h in main.cpp; stdout is a JSON-lines protocol only.
struct CachedTemplate {
    Embedding values;
    Encrypted ciphertext;
    std::string company;
    std::string fingerprint;
    Json sample;
    Json metadata;
};

// Diagnostic fingerprint of the actual serialized ciphertext, not a security proof.
template<class Object>
std::string CipherFingerprint(const Object& ct) {
    std::ostringstream bytes(std::ios::binary);
    Serial::Serialize(ct, bytes, SerType::BINARY);
    std::uint64_t hash = 14695981039346656037ULL;
    for (unsigned char c : bytes.str()) { hash ^= c; hash *= 1099511628211ULL; }
    std::ostringstream out; out << std::hex << hash;
    return out.str();
}

Json CipherSample(const Encrypted& ct) {
    const auto& poly = ct->GetElements().at(0).GetElementAtIndex(0);
    Json residues = Json::array();
    for (std::size_t i = 0; i < std::min<std::size_t>(4, poly.GetLength()); ++i) {
        std::ostringstream out; out << poly.GetValues()[i]; residues.push_back(out.str());
    }
    std::ostringstream modulus; modulus << poly.GetModulus();
    return {{"residues", residues}, {"modulus", modulus.str()}, {"representation", "c0 / RNS limb 0 / stored residues"}};
}

Json CipherInfo(const Encrypted& ct) {
    const auto& element = ct->GetElements().at(0);
    const double scale = ct->GetScalingFactor();
    const auto cp=std::dynamic_pointer_cast<CryptoParametersCKKSRNS>(ct->GetCryptoParameters());
    const auto tech=cp->GetScalingTechnique();
    const bool flexible=tech==FLEXIBLEAUTO || tech==FLEXIBLEAUTOEXT;
    const auto q=element.GetParams()->GetModulus();
    return {{"remaining_modulus_bits", q.GetMSB()}, {"noise_scale_deg", ct->GetNoiseScaleDeg()},
        {"scaling_technique",tech==FLEXIBLEAUTOEXT?"FLEXIBLEAUTOEXT":tech==FLEXIBLEAUTO?"FLEXIBLEAUTO":"other"},
        {"effective_scale_bits",flexible && scale>0?Json(std::log2(scale)):Json(nullptr)},
        {"decode_reference_bits",ct->GetCryptoContext()->GetEncodingParams()->GetPlaintextModulus()},
        {"slots", ct->GetSlots()}, {"ring_dimension", ct->GetCryptoContext()->GetRingDimension()},
        {"components", ct->GetElements().size()}, {"level", ct->GetLevel()},
        {"rns_towers", element.GetNumOfElements()},
        {"scale_bits", scale > 0 && std::isfinite(scale) ? Json(std::log2(scale)) : Json(nullptr)}};
}

Json PrecisionEstimate(const Plaintext& pt, const Encrypted& ct) {
    const auto cp=std::dynamic_pointer_cast<CryptoParametersCKKSRNS>(ct->GetCryptoParameters());
    const auto tech=cp->GetScalingTechnique();
    if(ct->GetElements()[0].GetNumOfElements()<=1 || (tech!=FLEXIBLEAUTO&&tech!=FLEXIBLEAUTOEXT) ||
       ct->GetCryptoContext()->GetCKKSDataType()!=REAL || cp->GetExecutionMode()!=EXEC_EVALUATION)
        return {{"kind","Unavailable"},{"reason","Estimator normalization verified only for multi-limb REAL flexible scaling in EXEC_EVALUATION"}};
    try {
        double error=pt->GetLogError(),precision=pt->GetLogPrecision();
        if (!std::isfinite(error)||!std::isfinite(precision)) return {{"kind","Unavailable"}};
        return {{"kind","Estimated"},{"log_error",error},{"precision_bits",precision},
            {"slot_stddev_estimate",std::exp2(-precision)},
            {"scope","REAL Decode aggregate approximation stddev estimate; not max error or correctness bound"}};
    } catch (const std::exception& e) {return {{"kind","Unavailable"},{"reason",e.what()}};}
}

class MembershipWorker {
    Context context;
    JointKeys keys;
    std::size_t count;
    std::map<std::string, CachedTemplate> gallery;
    std::set<std::string> company_ids;
    std::string worker_id, public_fingerprint;
    double key_ms{0}, initial_encrypt_ms{0}, initial_total_ms{0};
    std::size_t encrypted_count{0}, query_count{0}, revision{0}, policy_revision{0};
    double threshold{0};
    bool initialized{false};

    CachedTemplate EncryptRow(const Json& row, double& encrypt_ms) {
        const auto company = row.at("company").get<std::string>();
        if (!company_ids.count(company))
            throw std::runtime_error("Unknown company");
        auto values = ReadVector(row);
        auto start = Clock::now();
        auto ct = EncryptVector(context, keys.public_key, values);
        encrypt_ms += Milliseconds(Clock::now() - start);
        auto fingerprint = CipherFingerprint(ct);
        auto sample = CipherSample(ct);
        auto metadata = CipherInfo(ct);
        return {std::move(values), std::move(ct), company, fingerprint, sample, metadata};
    }
public:
    explicit MembershipWorker(std::size_t n) : count(n) {
        for (std::size_t i = 0; i < count; ++i) company_ids.insert(CompanyName(i));
        const auto start = Clock::now();
        context = MakeContext();
        keys = GenerateJointKeys(context, count, std::cerr);
        key_ms = Milliseconds(Clock::now() - start);
        public_fingerprint = CipherFingerprint(keys.public_key);
        worker_id = std::to_string(Clock::now().time_since_epoch().count());
    }
    Json Status(bool verify = false) const {
        Json fingerprints = Json::object(), samples = Json::object(), metadata = Json::object();
        for (const auto& [id, entry] : gallery) fingerprints[id] = verify ? CipherFingerprint(entry.ciphertext) : entry.fingerprint;
        for (const auto& [id, entry] : gallery) samples[id] = entry.sample;
        for (const auto& [id, entry] : gallery) metadata[id] = entry.metadata;
        return {{"worker_id", worker_id}, {"initialized", initialized}, {"parties", count},
            {"public_key_fingerprint", public_fingerprint}, {"key_generation_count", 1}, {"template_encrypt_count", encrypted_count},
            {"query_count", query_count}, {"gallery_revision", revision}, {"policy_revision", policy_revision}, {"ciphertext_samples", samples}, {"ciphertext_metadata", metadata},
            {"ckks", {{"logical_slots", kSlots}, {"embedding_dimensions", kSlots}, {"ring_dimension", context->GetRingDimension()}, {"ring_complex_capacity", context->GetRingDimension()/2}, {"multiplicative_depth", 3}, {"configured_scale_bits", 50}}},
            {"templates", gallery.size()}, {"ciphertext_fingerprints", fingerprints},
            {"key_setup_ms", key_ms}, {"initial_enrollment_encrypt_ms", initial_encrypt_ms},
            {"initial_setup_total_ms", initial_total_ms}, {"threshold", threshold}};
    }
    Json Handle(const Json& request) {
        const auto op = request.at("op").get<std::string>();
        if (op == "init") {
            if (initialized) throw std::runtime_error("Worker is already initialized");
            const auto start = Clock::now();
            const double policy = request.at("threshold").get<double>();
            if (!std::isfinite(policy) || policy < -1 || policy > 1) throw std::runtime_error("Invalid threshold");
            std::map<std::string, CachedTemplate> initial;
            double encrypt_ms = 0;
            for (const auto& row : request.at("enrollments")) {
                const auto id = row.at("id").get<std::string>();
                if (id.empty() || initial.count(id)) throw std::runtime_error("Duplicate/empty enrollment ID");
                initial.emplace(id, EncryptRow(row, encrypt_ms));
            }
            gallery = std::move(initial); threshold = policy; initialized = true;
            encrypted_count = gallery.size(); revision = 1;
            initial_encrypt_ms = encrypt_ms;
            initial_total_ms = key_ms + Milliseconds(Clock::now() - start);
            return Json::object();
        }
        if (!initialized) throw std::runtime_error("Initialize the worker first");
        if (op == "status") return {{"verified_fingerprints", Status(true).at("ciphertext_fingerprints")}};
        if (op == "set_threshold") {
            const double value = request.at("threshold").get<double>();
            if (!std::isfinite(value) || value < -1 || value > 1) throw std::runtime_error("Invalid threshold");
            if (value != threshold) { threshold = value; ++policy_revision; }
            return {{"threshold", threshold}};
        }
        if (op == "add") {
            const auto& row = request.at("enrollment");
            const auto id = row.at("id").get<std::string>();
            if (id.empty() || gallery.count(id)) throw std::runtime_error("Duplicate/empty enrollment ID");
            double ms = 0;
            auto entry = EncryptRow(row, ms);
            gallery.emplace(id, std::move(entry)); ++encrypted_count; ++revision;
            return {{"added_id", id}, {"enrollment_encrypt_ms", ms}};
        }
        if (op == "remove") {
            const auto id = request.at("id").get<std::string>();
            if (gallery.erase(id)) ++revision;
            return {{"removed_id", id}};
        }
        if (op != "query") throw std::runtime_error("Unknown worker operation");
        const auto total_start = Clock::now();
        const auto& row = request.at("query");
        const auto values = ReadVector(row);
        const bool precision_debug=request.value("precision_debug",false);
        // "cipher": Enc(q) x Enc(x) with relinearization. "plain": Gate's plaintext q x Enc(x), no relinearization.
        const auto query_mode = request.value("query_mode", std::string("cipher"));
        if (query_mode != "cipher" && query_mode != "plain") throw std::runtime_error("Unknown query_mode");
        const bool plain_query = query_mode == "plain";
        std::vector<Plaintext> fused_plaintexts; fused_plaintexts.reserve(gallery.size());

        // Plain reference path includes every dot product, max selection and Gate decision.
        auto start = Clock::now();
        std::vector<double> plain;
        plain.reserve(gallery.size());
        double plain_best = -2;
        for (const auto& [id, entry] : gallery) {
            const auto score = PlainScore(values, entry.values);
            plain.push_back(score); plain_best = std::max(plain_best, score);
        }
        const bool plain_allow = plain_best >= threshold;
        const double fp64_ms = Milliseconds(Clock::now() - start);

        // Encrypted reference path excludes the FP64 baseline and observer validation.
        const auto ckks_start = Clock::now();
        start = Clock::now();
        // query_ms is encode+encrypt in cipher mode and encode only in plain mode.
        Encrypted encrypted_query;
        Plaintext plain_query_slots;
        if (plain_query) plain_query_slots = context->MakeCKKSPackedPlaintext(values, 1, 0, nullptr, kSlots);
        else encrypted_query = EncryptVector(context, keys.public_key, values);
        const double query_ms = Milliseconds(Clock::now() - start);
        start = Clock::now();
        std::vector<Encrypted> matches;
        matches.reserve(gallery.size());
        for (const auto& [id, entry] : gallery)
            matches.push_back(plain_query
                ? context->EvalSum(context->EvalMult(entry.ciphertext, plain_query_slots), kSlots)
                : context->EvalInnerProduct(encrypted_query, entry.ciphertext, kSlots));
        const double match_ms = Milliseconds(Clock::now() - start);
        start = Clock::now();
        std::vector<std::vector<Encrypted>> partials;
        if (!matches.empty()) for (std::size_t p = 0; p < count; ++p)
            partials.push_back(p == 0 ? context->MultipartyDecryptLead(matches, keys.parties[p].key.secretKey)
                                     : context->MultipartyDecryptMain(matches, keys.parties[p].key.secretKey));
        const double partial_ms = Milliseconds(Clock::now() - start);
        double fusion_ms = 0, best = -2;
        std::vector<double> decoded;
        decoded.reserve(matches.size());
        for (std::size_t index = 0; index < matches.size(); ++index) {
            start = Clock::now();
            std::vector<Encrypted> shares;
            for (const auto& p : partials) shares.push_back(p[index]);
            Plaintext pt;
            auto result = context->MultipartyDecryptFusion(shares, &pt);
            if (!result.isValid || !pt) throw std::runtime_error("Worker fusion failed");
            const auto score = pt->GetCKKSPackedValue().at(0).real();
            fusion_ms += Milliseconds(Clock::now() - start);
            if (!std::isfinite(score)) throw std::runtime_error("Nonfinite worker score");
            best = std::max(best, score);
            decoded.push_back(score);
            fused_plaintexts.push_back(pt);
        }
        const bool ckks_allow = best >= threshold;
        const double ckks_ms = Milliseconds(Clock::now() - ckks_start);

        start = Clock::now();
        double max_error = 0;
        Json scores = Json::array();
        std::size_t index = 0;
        for (const auto& [id, entry] : gallery) {
            max_error = std::max(max_error, std::abs(decoded[index] - plain[index]));
            scores.push_back({{"template", id}, {"company", entry.company}, {"fp64", plain[index]}, {"ckks", decoded[index]}});
            ++index;
        }
        ++query_count;
        const bool mismatch = ckks_allow != plain_allow;
        Json query = {{"id", row.at("id")}, {"threshold", threshold},
            {"fp64_best", gallery.empty() ? Json(nullptr) : Json(plain_best)},
            {"ckks_best", gallery.empty() ? Json(nullptr) : Json(best)},
            {"fp64_allow", plain_allow}, {"ckks_allow", ckks_allow},
            {"decision_mismatch", mismatch}, {"max_abs_error", max_error}, {"scores", scores}};
        Json comparison = {{"templates", gallery.size()}, {"parties", count}, {"query_mode", query_mode},
            {"threshold", threshold}, {"key_setup_excluded", true}, {"enrollment_encryption_excluded", true},
            {"fp64", {{"match_decide_ms", fp64_ms}, {"allow", plain_allow}}},
            {"ckks", {{"query_encrypt_match_decrypt_decide_ms", ckks_ms}, {"allow", ckks_allow},
                {"query_encrypt_ms", query_ms}, {"match_ms", match_ms},
                {"partial_decrypt_ms", partial_ms}, {"fusion_ms", fusion_ms}}},
            {"core_time_ratio", fp64_ms > 0 ? Json(ckks_ms/fp64_ms) : Json(nullptr)},
            {"decision_agreement", !mismatch}, {"scope", "same normalized query and gallery; sequential C++ core only; FP64 first; no network"}};
        const double validation_ms = Milliseconds(Clock::now() - start);
        const double query_total_ms = Milliseconds(Clock::now()-total_start);
        Json trace = nullptr;
        const auto trace_start = Clock::now();
        if (request.value("trace", false)) {
            trace = {{"query_id", row.at("id")}, {"worker_id", worker_id},
                {"gallery_revision", revision}, {"policy_revision", policy_revision}, {"query_mode", query_mode},
                {"query_metadata", plain_query ? Json(nullptr) : CipherInfo(encrypted_query)},
                {"query_sample", plain_query ? Json(nullptr) : CipherSample(encrypted_query)},
                {"query_ciphertext", plain_query ? Json(nullptr) : Json(CipherFingerprint(encrypted_query))},
                {"score_ciphertexts", Json::array()}, {"partial_decryptions", Json::array()},
                {"fusion_shares_per_score", count}};
            std::size_t t = 0;
            for (const auto& [id, entry] : gallery) {
                trace["score_ciphertexts"].push_back({{"template", id}, {"company", entry.company},
                    {"metadata", CipherInfo(matches[t])}, {"sample", CipherSample(matches[t])}, {"fingerprint", CipherFingerprint(matches[t++])}});
            }
            if (!matches.empty()) for (std::size_t p = 0; p < count; ++p) {
                Json items = Json::array();
                t = 0;
                for (const auto& [id, entry] : gallery)
                    items.push_back({{"template", id}, {"company", entry.company},
                        {"fingerprint", CipherFingerprint(partials[p][t++])}});
                trace["partial_decryptions"].push_back({{"party", CompanyName(p)},
                    {"api", p == 0 ? "MultipartyDecryptLead" : "MultipartyDecryptMain"}, {"items", items}});
            }
        }
        const double trace_ms=Milliseconds(Clock::now()-trace_start);
        const auto debug_start=Clock::now();
        Json precision_debug_report=nullptr;
        if (precision_debug) {
            Json input_estimate;
            if (plain_query) input_estimate={{"kind","Unavailable"},{"reason","Plaintext query: no input ciphertext exists"}};
            else try {
                std::vector<Encrypted> shares;
                for(std::size_t p=0;p<count;++p) {
                    auto share=p==0?context->MultipartyDecryptLead({encrypted_query},keys.parties[p].key.secretKey)
                                   :context->MultipartyDecryptMain({encrypted_query},keys.parties[p].key.secretKey);
                    shares.push_back(share.at(0));
                }
                Plaintext input;
                auto result=context->MultipartyDecryptFusion(shares,&input);
                input_estimate=result.isValid&&input?PrecisionEstimate(input,encrypted_query):Json({{"kind","Unavailable"}});
            } catch(const std::exception& e){input_estimate={{"kind","Unavailable"},{"reason",e.what()}};}
            Json final=Json::array();std::size_t i=0;
            for(const auto& [id,entry]:gallery) {
                final.push_back({{"template",id},{"metadata",CipherInfo(matches[i])},{"estimate",PrecisionEstimate(fused_plaintexts[i],matches[i])}});
                ++i;
            }
            precision_debug_report={{"input",{{"metadata",plain_query?Json(nullptr):CipherInfo(encrypted_query)},{"estimate",input_estimate}}},
                {"final",final},{"intermediate",{{"kind","Unavailable"},{"reason","Internal EvalMult/EvalSum not instrumented"}}},
                {"modulus_headroom",{{"kind","Unavailable"},{"reason","No coefficient-norm/correctness bound measured"}}}};
        }
        const double precision_debug_ms=Milliseconds(Clock::now()-debug_start);
        return {{"passed", !mismatch && max_error <= kMaxError}, {"templates", gallery.size()},
            {"query", query}, {"query_mode", query_mode}, {"precision_diagnostics", precision_debug_report}, {"precision_diagnostics_ms", precision_debug?Json(precision_debug_ms):Json(nullptr)}, {"comparison", comparison}, {"ckks_core_ms", ckks_ms}, {"validation_ms", validation_ms}, {"fp64_ms", fp64_ms}, {"query_encrypt_ms", query_ms},
            {"match_ms", match_ms}, {"partial_decrypt_ms", partial_ms}, {"fusion_ms", fusion_ms},
            {"worker_query_total_ms", query_total_ms}, {"trace", trace},
            {"trace_ms", trace_ms}};

    }
};

int RunWorker(int argc, char** argv) {
    if (argc != 4 || std::string(argv[1]) != "--worker" || std::string(argv[2]) != "--parties")
        throw std::runtime_error("Usage: mpckks_membership --worker --parties N (N >= 2)");
    const std::string value = argv[3];
    std::size_t used = 0;
    const auto count = std::stoul(value, &used);
    if (used != value.size() || value.find_first_not_of("0123456789") != std::string::npos || count < 2) throw std::runtime_error("Worker requires N >= 2");
    MembershipWorker worker(count);
    std::cout << Json({{"ok", true}, {"worker", worker.Status()}}).dump() << std::endl;
    std::string line;
    while (std::getline(std::cin, line)) {
        Json request, reply;
        try {
            request = Json::parse(line);
            reply = worker.Handle(request); reply["ok"] = true;
        } catch (const std::exception& error) {
            reply = {{"ok", false}, {"error", error.what()}};
        }
        reply["request_id"] = (request.is_object() ? request.value("request_id", Json(nullptr)) : Json(nullptr));
        reply["worker"] = worker.Status();
        std::cout << reply.dump() << std::endl;
    }
    return 0;
}
