cmake_minimum_required(VERSION 3.18)
project(autotrader_native_core LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
execute_process(
  COMMAND "${Python_EXECUTABLE}" -m pybind11 --cmakedir
  OUTPUT_VARIABLE pybind11_DIR
  OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE pybind11_cmake_result
)
if(NOT "${pybind11_cmake_result}" STREQUAL "0")
  message(FATAL_ERROR "Could not locate pybind11 CMake package directory")
endif()
find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(_native src/bindings.cpp)
target_include_directories(_native PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_compile_features(_native PRIVATE cxx_std_17)
set_target_properties(_native PROPERTIES
  LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/../src/autotrader"
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/../src/autotrader"
  CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN ON
)
if(MSVC)
  target_compile_options(_native PRIVATE /W4 /WX)
else()
  target_compile_options(_native PRIVATE -Wall -Wextra -Wpedantic -Werror)
endif()
