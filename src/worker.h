// Included in main.cpp's anonymous namespace; stdout is a JSON-lines protocol only.
//
// Packing layouts (chosen when the worker starts; changing it means new keys and a re-encrypted gallery):
//   none        one ciphertext per person, 512 slots (the original baseline)
//   horizontal  16 people per ciphertext, each in 512 consecutive slots; per-block sum by 9 rotations, then a slot mask
//   vertical    ciphertext k holds coordinate k of every person; a plaintext query needs only 512 scalar multiplications
//   diagonal    HyDia (PoPETs 2025) layout: ciphertext i holds the i-th generalized diagonal of each 512x512 block of
//               templates, so sum_i D[i] * Rot_i(q||...||q) puts person s's score in slot s (no per-person sum, no mask)
using Json = nlohmann::json;

Embedding ReadVector(const Json& row) {
    const auto name = row.at("id").get<std::string>();
    auto values = row.at("values").get<Embedding>();
    if (values.size() != kSlots) throw std::runtime_error(name + ": expected 512 dimensions");
    double norm2 = 0;
    for (double v : values) {
        if (!std::isfinite(v)) throw std::runtime_error(name + ": nonfinite embedding");
        norm2 += v * v;
    }
    if (!std::isfinite(norm2) || std::abs(std::sqrt(norm2) - 1.0) > 1e-5)
        throw std::runtime_error(name + ": embedding must have unit L2 norm (tolerance 1e-5)");
    return values;
}

constexpr std::uint32_t kPackedSlots = 8192;
constexpr std::size_t kPeoplePerBlock = kPackedSlots / kSlots;

std::vector<std::int32_t> HorizontalRotations() {
    std::vector<std::int32_t> rotations;
    for (std::int32_t step = 1; step < static_cast<std::int32_t>(kSlots); step <<= 1) rotations.push_back(step);
    return rotations;
}

struct CachedTemplate {
    Embedding values;
    Encrypted ciphertext;  // null in packed layouts
    std::string company;
    std::string fingerprint;
    Json sample;
    Json metadata;
};

struct PackedBlock {
    std::string company;
    std::vector<std::string> ids;
    Encrypted ciphertext;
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
    std::string packing;
    bool dynamic_companies;
    std::size_t membership_epoch{0};
    std::map<std::string, PartyKey> company_db_keys;
    std::map<std::string, EvalKey<DCRTPoly>> score_rekeys;
    std::map<std::string, CachedTemplate> gallery;
    std::set<std::string> company_ids;
    std::string worker_id, public_fingerprint;
    double key_ms{0}, initial_encrypt_ms{0}, initial_total_ms{0};
    std::size_t encrypted_count{0}, query_count{0}, revision{0}, policy_revision{0};
    double threshold{0};
    bool initialized{false};

    // Packed layouts are rebuilt lazily (at the next query) after any gallery change.
    bool packed_dirty{true};
    double packed_build_ms{0};
    std::size_t packed_builds{0};
    std::vector<PackedBlock> blocks;                              // horizontal
    std::vector<Encrypted> columns;                               // vertical: 512 coordinate ciphertexts
    std::string columns_fingerprint;
    Json columns_sample, columns_metadata;
    std::map<std::string, std::pair<std::size_t, std::size_t>> position;  // id -> (block, slot index within layout)

    bool Packed() const { return packing != "none"; }
    std::uint32_t Slots() const { return Packed() ? kPackedSlots : kSlots; }

    Encrypted EncryptSlots(const std::vector<double>& values, const PublicKey<DCRTPoly>& public_key) const {
        return context->Encrypt(public_key, context->MakeCKKSPackedPlaintext(values, 1, 0, nullptr, Slots()));
    }

    PartyKey GenerateDatabaseKey(const std::string& company) const {
        auto key = context->KeyGen();
        if (!key.good()) throw std::runtime_error("Company " + company + " database key generation failed");
        return key;
    }

    void ActivateMembership(std::map<std::string, PartyKey> next_db_keys) {
        const auto start = Clock::now();
        std::set<std::string> next_ids;
        for (const auto& entry : next_db_keys) next_ids.insert(entry.first);
        const auto epoch = membership_epoch + 1;
        const std::vector<std::string> roster(next_ids.begin(), next_ids.end());
        auto next_keys = GenerateJointPublicKeys(context, roster, "score-epoch-" + std::to_string(epoch));
        std::map<std::string, EvalKey<DCRTPoly>> next_rekeys;
        for (const auto& [company, key] : next_db_keys)
            next_rekeys.emplace(company, context->ReKeyGen(key.secretKey, next_keys.public_key));
        auto next_fingerprint = CipherFingerprint(next_keys.public_key);

        for (const auto& [company, key] : next_db_keys) {
            if (!company_db_keys.count(company)) context->EvalAtIndexKeyGen(key.secretKey, HorizontalRotations());
        }
        for (const auto& [company, key] : company_db_keys) {
            if (!next_db_keys.count(company)) context->ClearEvalAutomorphismKeys(key.publicKey->GetKeyTag());
        }
        company_db_keys = std::move(next_db_keys);
        company_ids = std::move(next_ids);
        keys = std::move(next_keys);
        score_rekeys = std::move(next_rekeys);
        public_fingerprint = std::move(next_fingerprint);
        count = company_ids.size();
        membership_epoch = epoch;
        key_ms = Milliseconds(Clock::now() - start);
    }

    Json ChangeMembership(const Json& request, bool join) {
        if (!dynamic_companies) throw std::runtime_error("Membership changes require --dynamic-companies");
        const auto company = request.at("company").get<std::string>();
        auto next_db_keys = company_db_keys;
        if (join) {
            if (company.empty() || company_ids.count(company)) throw std::runtime_error("Duplicate/empty company ID");
            next_db_keys.emplace(company, GenerateDatabaseKey(company));
            ActivateMembership(std::move(next_db_keys));
            return {{"joined", company}};
        }
        if (!next_db_keys.erase(company)) throw std::runtime_error("Unknown company");
        if (next_db_keys.size() < 2) throw std::runtime_error("Worker requires at least two active companies");
        ActivateMembership(std::move(next_db_keys));
        std::size_t removed = 0;
        for (auto it = gallery.begin(); it != gallery.end();) {
            if (it->second.company == company) { it = gallery.erase(it); ++removed; }
            else ++it;
        }
        blocks.erase(std::remove_if(blocks.begin(), blocks.end(), [&](const PackedBlock& block) {
            return block.company == company;
        }), blocks.end());
        position.clear();
        for (std::size_t i = 0; i < blocks.size(); ++i) {
            for (std::size_t p = 0; p < blocks[i].ids.size(); ++p)
                position.emplace(blocks[i].ids[p], std::make_pair(i, p));
        }
        if (removed) ++revision;
        return {{"left", company}, {"removed", removed}};
    }

    CachedTemplate EncryptRow(const Json& row, double& encrypt_ms) {
        const auto company = row.at("company").get<std::string>();
        if (!company_ids.count(company))
            throw std::runtime_error("Unknown company");
        auto values = ReadVector(row);
        if (Packed()) return {std::move(values), nullptr, company, "", nullptr, nullptr};
        auto start = Clock::now();
        auto ct = EncryptVector(context, keys.public_key, values);
        encrypt_ms += Milliseconds(Clock::now() - start);
        auto fingerprint = CipherFingerprint(ct);
        auto sample = CipherSample(ct);
        auto metadata = CipherInfo(ct);
        return {std::move(values), std::move(ct), company, fingerprint, sample, metadata};
    }

    void AddRow(const Json& row, double& encrypt_ms) {
        const auto id = row.at("id").get<std::string>();
        if (id.empty() || gallery.count(id)) throw std::runtime_error("Duplicate/empty enrollment ID");
        gallery.emplace(id, EncryptRow(row, encrypt_ms));
        if (!Packed()) ++encrypted_count;
    }

    bool RemoveRow(const std::string& id) {
        if (!gallery.erase(id)) return false;
        // A row can be registered again with the same ID before the next lazy rebuild.
        const auto where = position.find(id);
        if (packing == "horizontal" && where != position.end()) blocks.at(where->second.first).ciphertext.reset();
        return true;
    }

    // Each company encrypts only its own people; Gate concatenates (horizontal) or adds (vertical) the ciphertexts.
    void BuildPacked() {
        const auto start = Clock::now();
        std::vector<PackedBlock> previous = std::move(blocks);
        blocks.clear(); columns.clear(); position.clear();
        columns_fingerprint.clear(); columns_sample = nullptr; columns_metadata = nullptr;
        std::map<std::string, std::vector<std::string>> by_company;
        for (const auto& [id, entry] : gallery) by_company[entry.company].push_back(id);
        if (packing == "horizontal") {
            for (const auto& [company, ids] : by_company) {
                for (std::size_t first = 0; first < ids.size(); first += kPeoplePerBlock) {
                    PackedBlock block;
                    block.company = company;
                    std::vector<double> slots(kPackedSlots, 0.0);
                    for (std::size_t p = 0; p < kPeoplePerBlock && first + p < ids.size(); ++p) {
                        const auto& id = ids[first + p];
                        const auto& values = gallery.at(id).values;
                        std::copy(values.begin(), values.end(), slots.begin() + p * kSlots);
                        position[id] = {blocks.size(), p};
                        block.ids.push_back(id);
                    }
                    // A block whose members are unchanged keeps its ciphertext: only touched blocks are re-encrypted.
                    const auto same = std::find_if(previous.begin(), previous.end(), [&](const PackedBlock& old) {
                        return old.ciphertext && old.company == block.company && old.ids == block.ids;
                    });
                    if (same != previous.end()) {
                        block = *same;
                    } else {
                        const auto& public_key = dynamic_companies ? company_db_keys.at(company).publicKey : keys.public_key;
                        block.ciphertext = EncryptSlots(slots, public_key);
                        ++encrypted_count;
                        block.fingerprint = CipherFingerprint(block.ciphertext);
                        block.sample = CipherSample(block.ciphertext);
                        block.metadata = CipherInfo(block.ciphertext);
                    }
                    blocks.push_back(std::move(block));
                }
            }
        } else if (!gallery.empty()) {
            if (gallery.size() > kPackedSlots) throw std::runtime_error("Vertical and diagonal packing hold at most 8192 people");
            std::size_t slot = 0;
            for (const auto& [id, entry] : gallery) position[id] = {0, slot++};
            columns.assign(kSlots, nullptr);
            for (const auto& [company, ids] : by_company) {
                for (std::size_t k = 0; k < kSlots; ++k) {
                    std::vector<double> slots(kPackedSlots, 0.0);
                    // vertical: coordinate k. diagonal: D[k][s] = v_s[(k + s mod 512) mod 512].
                    for (const auto& id : ids) {
                        const std::size_t s = position.at(id).second;
                        slots[s] = gallery.at(id).values[packing == "diagonal" ? (k + s % kSlots) % kSlots : k];
                    }
                    auto ct = EncryptSlots(slots, keys.public_key);
                    ++encrypted_count;
                    columns[k] = columns[k] ? context->EvalAdd(columns[k], ct) : ct;
                }
            }
            columns_fingerprint = CipherFingerprint(columns[0]);
            columns_sample = CipherSample(columns[0]);
            columns_metadata = CipherInfo(columns[0]);
        }
        packed_dirty = false;
        ++packed_builds;
        packed_build_ms = Milliseconds(Clock::now() - start);
    }

    std::string TemplateFingerprint(const std::string& id, const CachedTemplate& entry, bool verify,
                                    const std::vector<std::string>& verified_blocks) const {
        if (!Packed()) return verify ? CipherFingerprint(entry.ciphertext) : entry.fingerprint;
        const auto where = position.find(id);
        if (packed_dirty || where == position.end()) return "pending-" + packing + "-pack";
        if (packing == "horizontal")
            return (verify ? verified_blocks.at(where->second.first) : blocks.at(where->second.first).fingerprint)
                + "#" + std::to_string(where->second.second);
        return columns_fingerprint + "@slot" + std::to_string(where->second.second);
    }

    // Diagnostic N-of-N decryption (Lead/Main/Fusion), used only by observer diagnostics.
    Plaintext JointDecrypt(const Encrypted& ct) const {
        std::vector<Encrypted> shares;
        for (std::size_t p = 0; p < count; ++p) {
            auto share = p == 0 ? context->MultipartyDecryptLead({ct}, keys.parties[p].key.secretKey)
                                : context->MultipartyDecryptMain({ct}, keys.parties[p].key.secretKey);
            shares.push_back(share.at(0));
        }
        Plaintext plain;
        const auto result = context->MultipartyDecryptFusion(shares, &plain);
        if (!result.isValid || !plain) throw std::runtime_error("Diagnostic joint decryption failed");
        return plain;
    }

    // Measured error of one pipeline checkpoint: decrypt it and compare with the exact FP64 value of that stage.
    Json StageReport(const std::string& stage, const Encrypted& ct, const std::vector<std::size_t>& slots,
                     const std::vector<double>& expected) const {
        const auto start = Clock::now();
        const auto plain = JointDecrypt(ct);
        const auto& decoded = plain->GetCKKSPackedValue();
        double max_error = 0, squares = 0;
        for (std::size_t i = 0; i < expected.size(); ++i) {
            const std::size_t slot = slots.empty() ? i : slots[i];
            const double error = std::abs(decoded.at(slot).real() - expected[i]);
            max_error = std::max(max_error, error);
            squares += error * error;
        }
        const double rms = expected.empty() ? 0 : std::sqrt(squares / static_cast<double>(expected.size()));
        const auto info = CipherInfo(ct);
        return {{"stage", stage}, {"max_abs_error", max_error}, {"rms_error", rms},
            {"error_bits", max_error > 0 ? Json(std::log2(max_error)) : Json(nullptr)},
            {"compared_slots", expected.size()}, {"level", info.at("level")},
            {"rns_towers", info.at("rns_towers")}, {"scale_bits", info.at("scale_bits")},
            {"remaining_modulus_bits", info.at("remaining_modulus_bits")},
            {"decrypt_ms", Milliseconds(Clock::now() - start)}};
    }

    std::vector<double> Replicated(const Embedding& values) const {
        std::vector<double> slots(kPackedSlots);
        for (std::size_t b = 0; b < kPeoplePerBlock; ++b) std::copy(values.begin(), values.end(), slots.begin() + b * kSlots);
        return slots;
    }

    Plaintext BlockMask() const {
        std::vector<double> mask(kPackedSlots, 0.0);
        for (std::size_t b = 0; b < kPeoplePerBlock; ++b) mask[b * kSlots] = 1.0;
        return context->MakeCKKSPackedPlaintext(mask, 1, 0, nullptr, kPackedSlots);
    }

    Encrypted BlockSums(Encrypted product) const {
        for (std::int32_t step = 1; step < static_cast<std::int32_t>(kSlots); step <<= 1)
            product = context->EvalAdd(product, context->EvalRotate(product, step));
        return product;
    }

    // Re-runs the pipeline for one target step by step and measures the error after every operation.
    Json ErrorStages(const Embedding& query, bool plain_query, const Encrypted& encrypted_query,
                     const Plaintext& plain_query_slots, const std::vector<Encrypted>& encrypted_coordinates,
                     const std::string& target) const {
        Json stages = Json::array();
        // Sums built with EvalMultNoRelin have three components; relinearize a copy before the diagnostic decryption.
        const auto checkpoint = [&](const Encrypted& sum) { return plain_query ? sum : context->Relinearize(sum); };
        const auto is_checkpoint = [](std::size_t terms) { return terms == 1 || terms == 8 || terms == 64 || terms == kSlots; };
        const auto& entry = gallery.at(target);
        std::string description;
        if (packing == "none") {
            description = "한 사람(최고 점수 템플릿)의 512칸 암호문";
            std::vector<double> products(kSlots);
            for (std::size_t i = 0; i < kSlots; ++i) products[i] = query[i] * entry.values[i];
            stages.push_back(StageReport("등록 암호문 Enc(x)", entry.ciphertext, {}, entry.values));
            if (!plain_query) stages.push_back(StageReport("질의 암호문 Enc(q)", encrypted_query, {}, query));
            const auto product = plain_query ? context->EvalMult(entry.ciphertext, plain_query_slots)
                                             : context->EvalMult(encrypted_query, entry.ciphertext);
            stages.push_back(StageReport("슬롯별 곱 q_i·x_i (EvalMult)", product, {}, products));
            const auto sum = context->EvalSum(product, kSlots);
            stages.push_back(StageReport("512칸 합산 (EvalSum, 회전 9회)", sum, {},
                                         std::vector<double>(kSlots, PlainScore(query, entry.values))));
        } else if (packing == "horizontal") {
            const auto& block = blocks.at(position.at(target).first);
            description = "최고 점수 템플릿이 들어 있는 블록 암호문 (" + std::to_string(block.ids.size()) + "명)";
            std::vector<double> packed(kPackedSlots, 0.0), products(kPackedSlots, 0.0), masked(kPackedSlots, 0.0), scores;
            std::vector<std::size_t> score_slots;
            for (std::size_t p = 0; p < block.ids.size(); ++p) {
                const auto& values = gallery.at(block.ids[p]).values;
                for (std::size_t i = 0; i < kSlots; ++i) {
                    packed[p * kSlots + i] = values[i];
                    products[p * kSlots + i] = query[i] * values[i];
                }
                scores.push_back(PlainScore(query, values));
                score_slots.push_back(p * kSlots);
                masked[p * kSlots] = scores.back();
            }
            stages.push_back(StageReport("등록 블록 암호문 Enc(x_1‖…‖x_16)", block.ciphertext, {}, packed));
            if (!plain_query) stages.push_back(StageReport("질의 암호문 Enc(q‖…‖q)", encrypted_query, {}, Replicated(query)));
            const auto product = plain_query ? context->EvalMult(block.ciphertext, plain_query_slots)
                                             : context->EvalMult(block.ciphertext, encrypted_query);
            stages.push_back(StageReport("슬롯별 곱 (EvalMult)", product, {}, products));
            const auto sums = BlockSums(product);
            stages.push_back(StageReport("블록별 합산 (회전 9회)", sums, score_slots, scores));
            stages.push_back(StageReport("슬롯 마스크 (점수 칸만 남김)", context->EvalMult(sums, BlockMask()), {}, masked));
        } else {
            const bool diagonal = packing == "diagonal";
            description = std::string(diagonal ? "전체 인원의 대각선 암호문 512개 (" : "전체 인원의 좌표별 암호문 512개 (")
                + std::to_string(gallery.size()) + "명)";
            std::vector<const Embedding*> people;
            for (const auto& [id, row] : gallery) people.push_back(&row.values);
            // Stored ciphertext k, slot s: vertical holds coordinate k; diagonal holds coordinate (k + s mod 512) mod 512.
            const auto coordinate = [&](std::size_t k, std::size_t s) { return diagonal ? (k + s % kSlots) % kSlots : k; };
            std::vector<double> first(people.size()), partial(people.size(), 0.0);
            for (std::size_t s = 0; s < people.size(); ++s) first[s] = (*people[s])[coordinate(0, s)];
            stages.push_back(StageReport(diagonal ? "대각선 암호문 Enc(diag_0)" : "좌표 암호문 Enc(col_0)", columns.at(0), {}, first));
            if (!plain_query)
                stages.push_back(diagonal
                    ? StageReport("질의 암호문 Enc(q‖…‖q)", encrypted_query, {}, Replicated(query))
                    : StageReport("질의 좌표 암호문 Enc(q_0)", encrypted_coordinates.at(0), {},
                                  std::vector<double>(people.size(), query[0])));
            auto rotated_plain = diagonal ? Replicated(query) : std::vector<double>();
            auto rotated_cipher = encrypted_query;
            Encrypted sum;
            for (std::size_t k = 0; k < kSlots; ++k) {
                Encrypted term;
                if (!diagonal) {
                    term = plain_query ? context->EvalMult(columns[k], query[k])
                                       : context->EvalMultNoRelin(columns[k], encrypted_coordinates[k]);
                } else if (plain_query) {
                    if (k) std::rotate(rotated_plain.begin(), rotated_plain.begin() + 1, rotated_plain.end());
                    term = context->EvalMult(columns[k],
                        context->MakeCKKSPackedPlaintext(rotated_plain, 1, 0, nullptr, kPackedSlots));
                } else {
                    if (k) rotated_cipher = context->EvalRotate(rotated_cipher, 1);
                    term = context->EvalMultNoRelin(columns[k], rotated_cipher);
                }
                sum = sum ? context->EvalAdd(sum, term) : term;
                for (std::size_t s = 0; s < people.size(); ++s) {
                    const std::size_t c = coordinate(k, s);
                    partial[s] += query[c] * (*people[s])[c];
                }
                if (is_checkpoint(k + 1))
                    stages.push_back(StageReport(std::string(diagonal ? "대각선 곱 누적 합 (" : plain_query ? "스칼라 곱 누적 합 (" : "암호문 곱 누적 합 (")
                        + std::to_string(k + 1) + "항)", checkpoint(sum), {}, partial));
            }
        }
        return {{"target", target}, {"description", description}, {"packing", packing}, {"stages", stages},
            {"method", "각 단계의 암호문을 진단용으로 공동 복호화해 같은 단계의 FP64 값과 비교한 실측 오차"},
            {"note", "측정값에는 진단용 공동 복호화 때 더해지는 잡음이 포함된다. 스케일이 작은 초기 단계일수록 그 비중이 크다."}};
    }

public:
    MembershipWorker(std::size_t n, std::string layout, bool dynamic)
        : count(n), packing(std::move(layout)), dynamic_companies(dynamic) {
        if (packing != "none" && packing != "horizontal" && packing != "vertical" && packing != "diagonal")
            throw std::runtime_error("Unknown packing (none, horizontal, vertical, diagonal)");
        if (dynamic_companies && packing != "horizontal")
            throw std::runtime_error("--dynamic-companies requires horizontal packing");
        for (std::size_t i = 0; i < count; ++i) company_ids.insert(CompanyName(i));
        const auto start = Clock::now();
        context = MakeContext(Slots(), dynamic_companies);
        if (Packed() && context->GetRingDimension() / 2 != kPackedSlots)
            throw std::runtime_error("Packed layouts expect ring dimension 16384");
        if (dynamic_companies) {
            std::map<std::string, PartyKey> initial_db_keys;
            for (const auto& company : company_ids) initial_db_keys.emplace(company, GenerateDatabaseKey(company));
            ActivateMembership(std::move(initial_db_keys));
        } else {
            auto rotations = packing == "horizontal" ? HorizontalRotations() : std::vector<std::int32_t>{};
            // One rotate-by-1 key applied 511 times instead of HyDia's 511 keys.
            if (packing == "diagonal") rotations.push_back(1);
            keys = GenerateJointKeys(context, count, std::cerr, !Packed(), rotations);
            public_fingerprint = CipherFingerprint(keys.public_key);
        }
        key_ms = Milliseconds(Clock::now() - start);
        worker_id = std::to_string(Clock::now().time_since_epoch().count());
    }
    Json Status(bool verify = false) const {
        Json fingerprints = Json::object(), samples = Json::object(), metadata = Json::object();
        std::vector<std::string> verified_blocks;
        if (verify && !packed_dirty && packing == "horizontal") {
            verified_blocks.reserve(blocks.size());
            for (const auto& block : blocks) verified_blocks.push_back(CipherFingerprint(block.ciphertext));
        }
        for (const auto& [id, entry] : gallery) {
            fingerprints[id] = TemplateFingerprint(id, entry, verify, verified_blocks);
            if (!Packed()) { samples[id] = entry.sample; metadata[id] = entry.metadata; continue; }
            const auto where = position.find(id);
            const bool built = !packed_dirty && where != position.end();
            samples[id] = !built ? Json(nullptr) : packing == "horizontal" ? blocks.at(where->second.first).sample : columns_sample;
            metadata[id] = !built ? Json(nullptr) : packing == "horizontal" ? blocks.at(where->second.first).metadata : columns_metadata;
        }
        const std::size_t ciphertexts = !Packed() ? gallery.size() : packed_dirty ? 0
            : packing == "horizontal" ? blocks.size() : columns.size();
        Json status = {{"worker_id", worker_id}, {"initialized", initialized}, {"parties", count},
            {"public_key_fingerprint", public_fingerprint}, {"key_generation_count", dynamic_companies ? membership_epoch : 1},
            {"template_encrypt_count", encrypted_count},
            {"query_count", query_count}, {"gallery_revision", revision}, {"policy_revision", policy_revision}, {"ciphertext_samples", samples}, {"ciphertext_metadata", metadata},
            {"ckks", {{"logical_slots", Slots()}, {"embedding_dimensions", kSlots}, {"ring_dimension", context->GetRingDimension()}, {"ring_complex_capacity", context->GetRingDimension()/2}, {"multiplicative_depth", 3}, {"configured_scale_bits", 50}}},
            {"packing", {{"mode", packing}, {"people_per_ciphertext", !Packed() ? 1 : packing == "horizontal" ? kPeoplePerBlock : kPackedSlots},
                {"stored_ciphertexts", ciphertexts}, {"pending_rebuild", Packed() && packed_dirty && !gallery.empty()},
                {"last_build_ms", packed_builds ? Json(packed_build_ms) : Json(nullptr)}, {"builds", packed_builds}}},
            {"templates", gallery.size()}, {"ciphertext_fingerprints", fingerprints},
            {"key_setup_ms", key_ms}, {"initial_enrollment_encrypt_ms", initial_encrypt_ms},
            {"initial_setup_total_ms", initial_total_ms}, {"threshold", threshold}};
        if (dynamic_companies) {
            status["active_companies"] = company_ids;
            status["membership_epoch"] = membership_epoch;
        }
        return status;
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
            if (!Packed()) encrypted_count = gallery.size();
            revision = 1; packed_dirty = true;
            initial_encrypt_ms = encrypt_ms;
            initial_total_ms = key_ms + Milliseconds(Clock::now() - start);
            return Json::object();
        }
        if (!initialized) throw std::runtime_error("Initialize the worker first");
        if (op == "status") return {{"verified_fingerprints", Status(true).at("ciphertext_fingerprints")}};
        if (op == "join" || op == "leave") return ChangeMembership(request, op == "join");
        if (op == "set_threshold") {
            const double value = request.at("threshold").get<double>();
            if (!std::isfinite(value) || value < -1 || value > 1) throw std::runtime_error("Invalid threshold");
            if (value != threshold) { threshold = value; ++policy_revision; }
            return {{"threshold", threshold}};
        }
        if (op == "add") {
            const auto& row = request.at("enrollment");
            double ms = 0;
            AddRow(row, ms);
            ++revision; packed_dirty = true;
            return {{"added_id", row.at("id")}, {"enrollment_encrypt_ms", ms}};
        }
        if (op == "add_many") {
            // All-or-nothing: validate and encrypt into a copy first.
            const auto backup = gallery;
            const auto backup_count = encrypted_count;
            double ms = 0;
            try {
                for (const auto& row : request.at("enrollments")) AddRow(row, ms);
            } catch (...) { gallery = backup; encrypted_count = backup_count; throw; }
            ++revision; packed_dirty = true;
            return {{"added", request.at("enrollments").size()}, {"enrollment_encrypt_ms", ms}};
        }
        if (op == "remove") {
            const auto id = request.at("id").get<std::string>();
            if (RemoveRow(id)) { ++revision; packed_dirty = true; }
            return {{"removed_id", id}};
        }
        if (op == "remove_many") {
            std::size_t removed = 0;
            for (const auto& id : request.at("ids").get<std::vector<std::string>>()) removed += RemoveRow(id);
            if (removed) { ++revision; packed_dirty = true; }
            return {{"removed", removed}};
        }
        if (op != "query") throw std::runtime_error("Unknown worker operation");
        const auto total_start = Clock::now();
        const auto& row = request.at("query");
        const auto values = ReadVector(row);
        const bool precision_debug=request.value("precision_debug",false);
        // "cipher": Enc(q) x Enc(x) with relinearization. "plain": Gate's plaintext q x Enc(x), no relinearization.
        const auto query_mode = request.value("query_mode", std::string(dynamic_companies ? "plain" : "cipher"));
        if (query_mode != "cipher" && query_mode != "plain") throw std::runtime_error("Unknown query_mode");
        const bool plain_query = query_mode == "plain";
        if (dynamic_companies && !plain_query) throw std::runtime_error("--dynamic-companies requires a plaintext query");

        // Packed layouts are (re)built here after gallery changes; this is enrollment cost, not query cost.
        double build_ms = 0;
        if (Packed() && packed_dirty) { BuildPacked(); build_ms = packed_build_ms; }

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
        std::vector<Encrypted> encrypted_coordinates;  // vertical + encrypted query: Enc(q_k, q_k, ..., q_k) for each k
        if (packing != "vertical") {
            const auto query_slots = Packed() ? Replicated(values) : values;
            if (plain_query) plain_query_slots = context->MakeCKKSPackedPlaintext(query_slots, 1, 0, nullptr, Slots());
            else encrypted_query = EncryptSlots(query_slots, keys.public_key);
        } else if (!plain_query) {
            encrypted_coordinates.reserve(kSlots);
            for (std::size_t k = 0; k < kSlots; ++k)
                encrypted_coordinates.push_back(EncryptSlots(std::vector<double>(kPackedSlots, values[k]), keys.public_key));
            encrypted_query = encrypted_coordinates.front();  // representative for the observer trace
        }
        const double query_ms = Milliseconds(Clock::now() - start);
        start = Clock::now();
        // One result ciphertext ("unit") per person, per block, or for everyone, depending on the layout.
        std::vector<Encrypted> matches;
        std::vector<std::string> unit_labels, unit_companies;
        std::string operation;
        if (packing == "none") {
            operation = plain_query ? "EvalSum(EvalMult(Enc(x_i), q), 512)" : "EvalInnerProduct(Enc(q), Enc(x_i), 512)";
            matches.reserve(gallery.size());
            for (const auto& [id, entry] : gallery) {
                matches.push_back(plain_query
                    ? context->EvalSum(context->EvalMult(entry.ciphertext, plain_query_slots), kSlots)
                    : context->EvalInnerProduct(encrypted_query, entry.ciphertext, kSlots));
                unit_labels.push_back(id); unit_companies.push_back(entry.company);
            }
        } else if (packing == "horizontal") {
            operation = std::string("블록마다 ") + (plain_query ? "EvalMult(Enc(블록), q‖…‖q)" : "EvalMult(Enc(블록), Enc(q‖…‖q))")
                + " → 회전 9회로 블록별 합산 → 슬롯 마스크 (암호문 하나에 16명)";
            const auto mask = BlockMask();
            std::map<std::string, std::size_t> per_company;
            for (const auto& block : blocks) {
                auto product = plain_query ? context->EvalMult(block.ciphertext, plain_query_slots)
                                           : context->EvalMult(block.ciphertext, encrypted_query);
                matches.push_back(context->EvalMult(BlockSums(product), mask));
                unit_labels.push_back(block.company + "-block-" + std::to_string(per_company[block.company]++) + " (" + std::to_string(block.ids.size()) + "명)");
                unit_companies.push_back(block.company);
            }
        } else if (packing == "diagonal" && !gallery.empty()) {
            operation = std::string("Σ_i Enc(diag_i) ⊙ Rot_i(") + (plain_query ? "q‖…‖q" : "Enc(q‖…‖q)")
                + "): 대각선 암호문 512개, 질의 회전 511회, 재선형화 1회 (칸마다 한 명의 점수)";
            Encrypted sum;
            if (plain_query) {
                auto rotated = Replicated(values);
                for (std::size_t i = 0; i < kSlots; ++i) {
                    if (i) std::rotate(rotated.begin(), rotated.begin() + 1, rotated.end());  // left by one slot
                    auto term = context->EvalMult(columns[i],
                        context->MakeCKKSPackedPlaintext(rotated, 1, 0, nullptr, kPackedSlots));
                    sum = sum ? context->EvalAdd(sum, term) : term;
                }
            } else {
                auto rotated = encrypted_query;
                for (std::size_t i = 0; i < kSlots; ++i) {
                    if (i) rotated = context->EvalRotate(rotated, 1);
                    auto term = context->EvalMultNoRelin(columns[i], rotated);
                    sum = sum ? context->EvalAdd(sum, term) : term;
                }
                sum = context->Relinearize(sum);
            }
            matches.push_back(sum);
            unit_labels.push_back("diagonal (" + std::to_string(gallery.size()) + "명)");
            unit_companies.push_back("ALL");
        } else if (!gallery.empty()) {
            operation = plain_query
                ? "Σ_k q_k · Enc(col_k): 스칼라 곱 512회와 덧셈만 사용 (회전·키 스위칭 없음, 암호문 하나에 전원)"
                : "Σ_k Enc(q_k) ⊙ Enc(col_k): 질의 암호문 512개, 암호문 곱 512회, 재선형화 1회";
            Encrypted sum;
            for (std::size_t k = 0; k < kSlots; ++k) {
                auto term = plain_query ? context->EvalMult(columns[k], values[k])
                                        : context->EvalMultNoRelin(columns[k], encrypted_coordinates[k]);
                sum = sum ? context->EvalAdd(sum, term) : term;
            }
            if (!plain_query) sum = context->Relinearize(sum);
            matches.push_back(sum);
            unit_labels.push_back("all-columns (" + std::to_string(gallery.size()) + "명)");
            unit_companies.push_back("ALL");
        }
        const double match_ms = Milliseconds(Clock::now() - start);
        double score_switch_ms = 0;
        if (dynamic_companies) {
            start = Clock::now();
            for (std::size_t i = 0; i < matches.size(); ++i) {
                const auto& company = unit_companies.at(i);
                if (matches[i]->GetKeyTag() != company_db_keys.at(company).publicKey->GetKeyTag())
                    throw std::runtime_error("Score uses the wrong company key");
                matches[i] = context->ReEncrypt(matches[i], score_rekeys.at(company));
                if (matches[i]->GetKeyTag() != keys.tag)
                    throw std::runtime_error("Score uses the wrong joint key");
            }
            score_switch_ms = Milliseconds(Clock::now() - start);
            operation += " → 회사별 점수를 현재 공동키로 전환 (ReEncrypt)";
        }
        start = Clock::now();
        std::vector<std::vector<Encrypted>> partials;
        if (!matches.empty()) for (std::size_t p = 0; p < count; ++p)
            partials.push_back(p == 0 ? context->MultipartyDecryptLead(matches, keys.parties[p].key.secretKey)
                                     : context->MultipartyDecryptMain(matches, keys.parties[p].key.secretKey));
        const double partial_ms = Milliseconds(Clock::now() - start);
        double best = -2;
        std::string best_id;
        std::vector<Plaintext> fused_plaintexts; fused_plaintexts.reserve(matches.size());
        start = Clock::now();
        for (std::size_t index = 0; index < matches.size(); ++index) {
            std::vector<Encrypted> shares;
            for (const auto& p : partials) shares.push_back(p[index]);
            Plaintext pt;
            auto result = context->MultipartyDecryptFusion(shares, &pt);
            if (!result.isValid || !pt) throw std::runtime_error("Worker fusion failed");
            fused_plaintexts.push_back(pt);
        }
        std::vector<double> decoded;
        std::vector<std::string> score_units;
        decoded.reserve(gallery.size());
        {
            std::size_t index = 0;
            for (const auto& [id, entry] : gallery) {
                std::size_t unit = index, slot = 0;
                if (packing == "horizontal") { unit = position.at(id).first; slot = position.at(id).second * kSlots; }
                else if (Packed()) { unit = 0; slot = position.at(id).second; }
                const auto score = fused_plaintexts.at(unit)->GetCKKSPackedValue().at(slot).real();
                if (!std::isfinite(score)) throw std::runtime_error("Nonfinite worker score");
                if (score > best) { best = score; best_id = id; }
                decoded.push_back(score);
                score_units.push_back(unit_labels.at(unit));
                ++index;
            }
        }
        const double fusion_ms = Milliseconds(Clock::now() - start);
        const bool ckks_allow = best >= threshold;
        const double ckks_ms = Milliseconds(Clock::now() - ckks_start);

        start = Clock::now();
        double max_error = 0;
        Json scores = Json::array();
        std::size_t index = 0;
        for (const auto& [id, entry] : gallery) {
            max_error = std::max(max_error, std::abs(decoded[index] - plain[index]));
            Json score = {{"template", id}, {"company", entry.company}, {"fp64", plain[index]}, {"ckks", decoded[index]}};
            if (Packed()) score["unit"] = score_units[index];
            scores.push_back(score);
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
            {"packing", packing}, {"result_ciphertexts", matches.size()},
            {"threshold", threshold}, {"key_setup_excluded", true}, {"enrollment_encryption_excluded", true},
            {"fp64", {{"match_decide_ms", fp64_ms}, {"allow", plain_allow}}},
            {"ckks", {{"query_encrypt_match_decrypt_decide_ms", ckks_ms}, {"allow", ckks_allow},
                {"query_encrypt_ms", query_ms}, {"match_ms", match_ms}, {"score_switch_ms", score_switch_ms},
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
                {"packing", packing}, {"operation", operation},
                {"query_metadata", encrypted_query ? CipherInfo(encrypted_query) : Json(nullptr)},
                {"query_sample", encrypted_query ? CipherSample(encrypted_query) : Json(nullptr)},
                {"query_ciphertext", encrypted_query ? Json(CipherFingerprint(encrypted_query)) : Json(nullptr)},
                {"score_ciphertexts", Json::array()}, {"partial_decryptions", Json::array()},
                {"fusion_shares_per_score", count}};
            for (std::size_t t = 0; t < matches.size(); ++t)
                trace["score_ciphertexts"].push_back({{"template", unit_labels[t]}, {"company", unit_companies[t]},
                    {"metadata", CipherInfo(matches[t])}, {"sample", CipherSample(matches[t])}, {"fingerprint", CipherFingerprint(matches[t])}});
            if (!matches.empty()) for (std::size_t p = 0; p < count; ++p) {
                Json items = Json::array();
                for (std::size_t t = 0; t < matches.size(); ++t)
                    items.push_back({{"template", unit_labels[t]}, {"company", unit_companies[t]},
                        {"fingerprint", CipherFingerprint(partials[p][t])}});
                trace["partial_decryptions"].push_back({{"party", keys.parties[p].name},
                    {"api", p == 0 ? "MultipartyDecryptLead" : "MultipartyDecryptMain"}, {"items", items}});
            }
        }
        const double trace_ms=Milliseconds(Clock::now()-trace_start);
        const auto debug_start=Clock::now();
        Json precision_debug_report=nullptr, error_stages=nullptr;
        if (precision_debug) {
            Json input_estimate;
            if (!encrypted_query) input_estimate={{"kind","Unavailable"},{"reason","Plaintext query: no input ciphertext exists"}};
            else try {
                input_estimate=PrecisionEstimate(JointDecrypt(encrypted_query),encrypted_query);
            } catch(const std::exception& e){input_estimate={{"kind","Unavailable"},{"reason",e.what()}};}
            Json final=Json::array();
            for(std::size_t i=0;i<matches.size();++i)
                final.push_back({{"template",unit_labels[i]},{"metadata",CipherInfo(matches[i])},{"estimate",PrecisionEstimate(fused_plaintexts[i],matches[i])}});
            precision_debug_report={{"input",{{"metadata",encrypted_query?CipherInfo(encrypted_query):Json(nullptr)},{"estimate",input_estimate}}},
                {"final",final},
                {"modulus_headroom",{{"kind","Unavailable"},{"reason","No coefficient-norm/correctness bound measured"}}}};
            if (!gallery.empty() && !dynamic_companies) {
                try { error_stages = ErrorStages(values, plain_query, encrypted_query, plain_query_slots, encrypted_coordinates, best_id); }
                catch (const std::exception& e) { error_stages = {{"error", e.what()}, {"stages", Json::array()}}; }
            }
        }
        const double precision_debug_ms=Milliseconds(Clock::now()-debug_start);
        return {{"passed", !mismatch && max_error <= kMaxError}, {"templates", gallery.size()},
            {"query", query}, {"query_mode", query_mode}, {"packing", packing}, {"packing_build_ms", build_ms},
            {"precision_diagnostics", precision_debug_report}, {"error_stages", error_stages},
            {"precision_diagnostics_ms", precision_debug?Json(precision_debug_ms):Json(nullptr)}, {"comparison", comparison}, {"ckks_core_ms", ckks_ms}, {"validation_ms", validation_ms}, {"fp64_ms", fp64_ms}, {"query_encrypt_ms", query_ms},
            {"match_ms", match_ms}, {"score_switch_ms", score_switch_ms},
            {"score_switches", dynamic_companies ? matches.size() : 0},
            {"partial_decrypt_ms", partial_ms}, {"fusion_ms", fusion_ms},
            {"worker_query_total_ms", query_total_ms}, {"trace", trace},
            {"trace_ms", trace_ms}};

    }
};

int RunWorker(int argc, char** argv) {
    const std::string usage = "Usage: mpckks_membership --worker --parties N "
                              "[--packing none|horizontal|vertical|diagonal] [--dynamic-companies] (N >= 2)";
    if (argc < 4 || std::string(argv[1]) != "--worker" || std::string(argv[2]) != "--parties")
        throw std::runtime_error(usage);
    const std::string value = argv[3];
    std::size_t used = 0;
    const auto count = std::stoul(value, &used);
    if (used != value.size() || value.find_first_not_of("0123456789") != std::string::npos || count < 2) throw std::runtime_error("Worker requires N >= 2");
    std::string packing = "none";
    int next_arg = 4;
    if (next_arg + 1 < argc && std::string(argv[next_arg]) == "--packing") {
        packing = argv[next_arg + 1];
        next_arg += 2;
    }
    const bool dynamic = next_arg < argc && std::string(argv[next_arg]) == "--dynamic-companies";
    if (next_arg + (dynamic ? 1 : 0) != argc) throw std::runtime_error(usage);
    MembershipWorker worker(count, std::move(packing), dynamic);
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
