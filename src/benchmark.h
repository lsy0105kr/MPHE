// Included in main.cpp's anonymous namespace; local plaintext-score research harness.
using Json = nlohmann::json;
struct Dataset {
    std::vector<std::string> companies;
    std::vector<EnrolledTemplate> templates;
    std::vector<Query> queries;
    std::string kind;
};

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

Dataset LoadDataset(const std::string& path, std::size_t count, bool redistribute) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot open embeddings: " + path);
    Json data; input >> data;
    if (data.at("schema") != "mphe-embeddings-v1" || data.at("source_kind") != "arcface")
        throw std::runtime_error("Expected ArcFace mphe-embeddings-v1 input");
    Dataset d;
    d.kind = "arcface";
    d.companies = data.at("companies").get<std::vector<std::string>>();
    std::set<std::string> companies(d.companies.begin(), d.companies.end()), ids;
    if (companies.size() != d.companies.size() || companies.size() < 2 || companies.size() > 4 || companies.count(""))
        throw std::runtime_error("Expected 2..4 unique nonempty company IDs");
    if (!redistribute && count != companies.size())
        throw std::runtime_error("--parties differs from manifest; use explicit --redistribute for cost experiment");
    for (const auto& row : data.at("enrollments")) {
        const auto company = row.at("company").get<std::string>();
        auto pos = std::find(d.companies.begin(), d.companies.end(), company);
        if (pos == d.companies.end()) throw std::runtime_error("Unknown company ID: " + company);
        const auto id = row.at("id").get<std::string>();
        if (id.empty() || !ids.insert(id).second) throw std::runtime_error("Duplicate/empty ID: " + id);
        const auto owner = redistribute ? d.templates.size() % count : std::size_t(pos - d.companies.begin());
        d.templates.push_back({id, owner, false, ReadVector(row)});
    }
    for (const auto& row : data.at("queries")) {
        const auto id = row.at("id").get<std::string>();
        if (id.empty() || !ids.insert(id).second) throw std::runtime_error("Duplicate/empty ID: " + id);
        d.queries.push_back({id, ReadVector(row), row.at("registered").get<bool>(), -1});
    }
    if (d.templates.empty() || d.queries.empty()) throw std::runtime_error("Empty gallery or queries");
    return d;
}

Dataset FixedSynthetic(std::size_t count, double threshold) {
    if (threshold <= 1e-6 || threshold >= 1 - 1e-6)
        throw std::runtime_error("Synthetic boundary benchmark requires 1e-6 < threshold < 1-1e-6");
    Dataset d; d.kind = "synthetic-fixed-gallery";
    for (std::size_t i = 0; i < count; ++i) d.companies.push_back(std::string(1, 'A' + i));
    for (std::size_t i = 0; i < 6; ++i)
        d.templates.push_back({"template-" + std::to_string(i), i % count, false, WalshVector(i)});
    auto unknown = WalshVector(511);
    for (double delta : {-1e-6, 1e-6}) {
        const double score = threshold + delta;
        auto v = WalshVector(0);
        for (std::size_t i = 0; i < v.size(); ++i) v[i] = score*v[i] + std::sqrt(1-score*score)*unknown[i];
        d.queries.push_back({delta < 0 ? "boundary-below" : "boundary-above", v, delta > 0, -1});
    }
    d.queries.push_back({"enrolled-like", MixWithUnknown(WalshVector(2), unknown), true, -1});
    d.queries.push_back({"unregistered", unknown, false, -1});
    return d;
}

template<class T> std::size_t SerializedBytes(const T& object) {
    std::ostringstream out(std::ios::binary);
    Serial::Serialize(object, out, SerType::BINARY);
    return out.str().size();
}

Json BenchmarkMode(const Dataset& d, std::size_t count, double threshold, bool single, bool& passed) {
    Json report;
    const auto setup_start = Clock::now();
    auto context = MakeContext();
    JointKeys keys;
    if (single) {
        auto key = context->KeyGen();
        context->EvalMultKeyGen(key.secretKey);
        context->EvalSumKeyGen(key.secretKey);
        keys.public_key = key.publicKey;
        keys.parties.push_back({"single-key", key});
    } else keys = GenerateJointKeys(context, count);
    report["key_setup_ms"] = Milliseconds(Clock::now() - setup_start);
    report["ring_dimension"] = context->GetRingDimension();
    report["public_key_bytes"] = SerializedBytes(keys.public_key);
    std::ostringstream mult, sums;
    context->SerializeEvalMultKey(mult, SerType::BINARY, keys.public_key->GetKeyTag());
    context->SerializeEvalSumKey(sums, SerType::BINARY, keys.public_key->GetKeyTag());
    report["evaluation_key_bytes"] = mult.str().size() + sums.str().size();
    std::vector<Encrypted> gallery;
    auto start = Clock::now();
    for (const auto& t : d.templates) gallery.push_back(EncryptVector(context, keys.public_key, t.values));
    report["enrollment_encrypt_ms"] = Milliseconds(Clock::now() - start);
    std::size_t gallery_bytes = 0;
    for (const auto& ct : gallery) gallery_bytes += SerializedBytes(ct);
    report["enrollment_bytes"] = gallery_bytes;
    double max_error = 0, query_ms = 0, match_ms = 0, partial_ms = 0, fusion_ms = 0;
    std::size_t query_bytes = 0, result_bytes = 0, partial_bytes = 0, mismatches = 0;
    report["queries"] = Json::array();
    for (const auto& q : d.queries) {
        start = Clock::now();
        auto encrypted = EncryptVector(context, keys.public_key, q.values);
        query_ms += Milliseconds(Clock::now() - start);
        query_bytes += SerializedBytes(encrypted);
        start = Clock::now();
        auto matches = EvaluateMatches(context, encrypted, gallery);
        match_ms += Milliseconds(Clock::now() - start);
        for (const auto& ct : matches) result_bytes += SerializedBytes(ct);
        std::vector<std::vector<Encrypted>> partials;
        if (!single) {
            start = Clock::now();
            for (std::size_t p = 0; p < count; ++p)
                partials.push_back(p == 0 ? context->MultipartyDecryptLead(matches, keys.parties[p].key.secretKey)
                                         : context->MultipartyDecryptMain(matches, keys.parties[p].key.secretKey));
            partial_ms += Milliseconds(Clock::now() - start);
            for (const auto& p : partials) for (const auto& ct : p) partial_bytes += SerializedBytes(ct);
        }
        double best = -2, best_plain = -2, query_error = 0;
        Json scores = Json::array();
        for (std::size_t i = 0; i < matches.size(); ++i) {
            Plaintext pt;
            start = Clock::now();
            DecryptResult result;
            if (single) result = context->Decrypt(keys.parties[0].key.secretKey, matches[i], &pt);
            else {
                std::vector<Encrypted> shares;
                for (const auto& p : partials) shares.push_back(p[i]);
                result = context->MultipartyDecryptFusion(shares, &pt);
            }
            if (!result.isValid || !pt) throw std::runtime_error("Benchmark decryption failed");
            const double score = pt->GetCKKSPackedValue().at(0).real();
            fusion_ms += Milliseconds(Clock::now() - start);
            if (!std::isfinite(score)) throw std::runtime_error("Nonfinite CKKS output");
            const double plain = PlainScore(q.values, d.templates[i].values);
            query_error = std::max(query_error, std::abs(score - plain));
            best = std::max(best, score); best_plain = std::max(best_plain, plain);
            scores.push_back({{"template", d.templates[i].name}, {"fp64", plain}, {"ckks", score}});
        }
        const bool mismatch = (best >= threshold) != (best_plain >= threshold);
        mismatches += mismatch;
        max_error = std::max(max_error, query_error);
        report["queries"].push_back({{"id", q.name}, {"fp64_best", best_plain}, {"ckks_best", best},
            {"margin", best_plain-threshold}, {"fp64_allow", best_plain >= threshold},
            {"ckks_allow", best >= threshold}, {"decision_mismatch", mismatch},
            {"registered_label", q.expected_allow}, {"max_abs_error", query_error}, {"scores", scores}});
    }
    report["query_encrypt_ms"] = query_ms; report["match_ms"] = match_ms;
    report["partial_decrypt_ms"] = partial_ms; report["fusion_or_single_decrypt_ms"] = fusion_ms;
    report["query_bytes"] = query_bytes; report["result_bytes"] = result_bytes;
    report["partial_bytes"] = partial_bytes; report["max_abs_error"] = max_error;
    report["decision_mismatches"] = mismatches;
    passed &= max_error <= kMaxError && mismatches == 0;
    context->ClearEvalMultKeys(); context->ClearEvalSumKeys();
    return report;
}

bool RunBenchmark(int argc, char** argv) {
    std::size_t count = 3;
    double threshold = std::numeric_limits<double>::quiet_NaN();
    bool redistribute = false;
    std::string input, output;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--benchmark") continue;
        if (arg == "--redistribute") { redistribute = true; continue; }
        if (i + 1 >= argc) throw std::runtime_error("Missing value for " + arg);
        const std::string value = argv[++i];
        std::size_t used = 0;
        if (arg == "--parties") {
            count = std::stoul(value, &used);
            if (used != value.size() || count < 2 || count > 4) throw std::runtime_error("Expected --parties 2|3|4");
        } else if (arg == "--threshold") {
            threshold = std::stod(value, &used);
            if (used != value.size()) throw std::runtime_error("Invalid threshold");
        } else if (arg == "--input") input = value;
        else if (arg == "--output") output = value;
        else throw std::runtime_error("Unknown option " + arg);
    }
    if (!std::isfinite(threshold) || threshold < -1 || threshold > 1)
        throw std::runtime_error("Benchmark requires explicit --threshold in [-1,1]");
    auto d = input.empty() ? FixedSynthetic(count, threshold) : LoadDataset(input, count, redistribute);
    Json report = {{"source_kind", d.kind}, {"parties", count}, {"threshold", threshold},
        {"templates", d.templates.size()}, {"query_count", d.queries.size()},
        {"redistributed", redistribute}, {"measurement", "single-process local; no network"}};
    report["owners"] = Json::array();
    for (const auto& t : d.templates) report["owners"].push_back({{"id", t.name}, {"owner_index", t.owner}});
    auto start = Clock::now();
    std::vector<double> plain;
    for (const auto& q : d.queries) for (const auto& t : d.templates) plain.push_back(PlainScore(q.values, t.values));
    report["fp64_ms"] = Milliseconds(Clock::now()-start);
    report["fp64_scores"] = plain;
    bool passed = true;
    report["single_ckks"] = BenchmarkMode(d, count, threshold, true, passed);
    report["nofn_ckks"] = BenchmarkMode(d, count, threshold, false, passed);
    report["passed"] = passed;
    std::cout << std::setprecision(16) << report.dump(2) << '\n';
    if (!output.empty()) {
        if (std::filesystem::exists(output)) throw std::runtime_error("Output exists: " + output);
        std::ofstream file(output);
        if (!file) throw std::runtime_error("Cannot write " + output);
        file << report.dump(2) << '\n';
    }
    return passed;
}
