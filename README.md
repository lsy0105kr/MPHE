# MPHE — Multi-Party Fuzzy Membership Testing with Leveled CKKS

MPHE is an OpenFHE prototype for 1:N fuzzy membership testing of normalized 512-dimensional embeddings. The worker computes encrypted similarity scores, combines a partial decryption from each active company, and applies a threshold. In the dynamic configuration, companies can join and leave a running worker while surviving companies' unchanged database ciphertexts are reused.

The prototype runs all parties in one process. That process holds the key shares and FP64 reference vectors, and the standard query path returns numeric scores. The final report's approximate aggregate circuit is a separate single-key benchmark.

## Environment and build

The commands below target Linux or WSL2. The worker requires a C++17 compiler, CMake 3.16+, **OpenFHE 1.6.1**, and nlohmann_json 3.2.0+. The lab setup used Ubuntu 22.04 under WSL2 with GCC 11.4. Python 3.10+ is needed for the shell and worker tests. The synthetic shell demo uses the Python standard library and requires no face model or images.

Use Git inside Linux or WSL2 to check out the repository with LF line endings in the shell launchers. Run commands from the repository root. The [dependency setup](demo/README.md#setup) shows how to install both C++ dependencies into a project-local prefix. Set the prefix below to the actual dependency location.

¤¤¤bash
DEPS_PREFIX="$PWD/build/openfhe-install"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$DEPS_PREFIX"
cmake --build build --parallel 2
¤¤¤

## Configuration and query modes

| Company configuration | Packing | Query modes | Entry point |
| --- | --- | --- | --- |
| Fixed roster | ¤none¤, ¤horizontal¤, ¤vertical¤, ¤diagonal¤ | ¤plain¤ or ¤cipher¤ (worker default) | Direct worker or webcam demo |
| Dynamic roster | ¤horizontal¤ | ¤plain¤ | ¤./mphe.sh¤ or direct worker with ¤--dynamic-companies¤ |

The [testbench guide](testbench/README.md#table-1-packing-layout--query--gallery-size) describes the packing layouts. In dynamic mode, each company has its own database key. Join or leave updates the joint score key and starts a new epoch. Unchanged horizontal blocks keep their ciphertexts, and the next query prepares any changed blocks.

## Run the demos

### Dynamic roster with synthetic vectors

¤¤¤bash
./mphe.sh --example
¤¤¤

The demo follows A·B → A·B·C → A·C. It prints four decisions (¤PASS¤, ¤PASS¤, ¤DENY¤, ¤PASS¤), checks that the worker and surviving database fingerprints stay the same, and reports three database encryptions. Run ¤./mphe.sh¤ for the interactive shell and enter ¤help¤ for commands.

To use a local embedding, run ¤add A alice ./alice.txt¤ and ¤query ./query.txt¤ in the shell. Accepted formats are 512 whitespace-separated numbers, a JSON array, or a JSON object with a ¤values¤ array. Values must be finite and L2-normalized. ¤query ID¤ reuses an input vector from the session. ¤./mphe.sh < commands.txt¤ runs a batch. Keys and database blocks live in memory, and worker logs are saved under ¤local/cli/¤.

### Fixed-roster webcam demo

Complete the optional [Python and model setup](demo/README.md#setup), then run:

¤¤¤bash
./demo/run.sh --non-interactive --check
./demo/run.sh --non-interactive
¤¤¤

Open [the local webcam UI](http://localhost:8765/) and use the query encryption switch to select plaintext or encrypted queries. The [webcam demo guide](demo/docs/demo-guide.md) covers the UI.

### Direct worker

¤¤¤bash
# Fixed roster
./build/mpckks_membership --worker --parties 3 --packing horizontal

# Dynamic roster
./build/mpckks_membership --worker --parties 2 --packing horizontal --dynamic-companies
¤¤¤

The worker accepts one JSON request per line and emits one JSON response per line. Use ¤query_mode¤ in a ¤query¤ request to choose ¤plain¤ or ¤cipher¤ where supported. [The Python client](scripts/cpp_worker.py) wraps the protocol, and the [membership tests](tests/test_company_membership.py) show initialization, enrollment, roster changes, and status checks.

## Validation and final report

¤¤¤bash
python3 -m unittest discover -s tests -p 'test_worker_cli.py' -v
python3 -m unittest discover -s tests -p 'test_company_membership.py' -v
¤¤¤

- [Final report experiment guide](docs/final-report-experiments.md) maps §§4.1–4.5 to code, commands, and the measured records.
- [Testbench instructions](testbench/README.md) cover dataset setup, options, and timing definitions.
- [Threshold output and database validation notes](docs/threshold-output-and-db-validation.md) describe the design context.

Keep research inputs, model weights, local embeddings, and generated logs under ¤local/¤. Git ignores these files and the build directory.
