cmake_minimum_required(VERSION 3.16)
project(mphe LANGUAGES CXX)

find_package(OpenFHE 1.6.1 EXACT CONFIG REQUIRED)
find_package(nlohmann_json 3.2.0 REQUIRED)
message(STATUS "OpenFHE ${BASE_OPENFHE_VERSION} (${OpenFHE_DIR})")

add_executable(mpckks_membership src/main.cpp)
target_compile_features(mpckks_membership PRIVATE cxx_std_17)
target_include_directories(mpckks_membership SYSTEM PRIVATE
    ${OPENMP_INCLUDES}
    "${OpenFHE_INCLUDE}"
    "${OpenFHE_INCLUDE}/third-party/include"
    "${OpenFHE_INCLUDE}/core"
    "${OpenFHE_INCLUDE}/pke"
    "${OpenFHE_INCLUDE}/binfhe"
)

# Match the installed OpenFHE package's compiler and linker options.
separate_arguments(openfhe_compile_options NATIVE_COMMAND "${OpenFHE_CXX_FLAGS}")
separate_arguments(openfhe_link_options NATIVE_COMMAND "${OpenFHE_EXE_LINKER_FLAGS}")
target_compile_options(mpckks_membership PRIVATE ${openfhe_compile_options})
target_link_options(mpckks_membership PRIVATE ${openfhe_link_options})
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_link_options(mpckks_membership PRIVATE "LINKER:--no-as-needed")
endif()
target_link_libraries(mpckks_membership PRIVATE ${OpenFHE_LIBRARIES})

target_link_libraries(mpckks_membership PRIVATE nlohmann_json::nlohmann_json)
