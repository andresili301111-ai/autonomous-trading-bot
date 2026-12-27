#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;

namespace {
double book_imbalance(const std::vector<std::uint64_t>& bids,
                      const std::vector<std::uint64_t>& asks) {
    if (bids.empty() || asks.empty()) {
        throw std::invalid_argument("bid_sizes and ask_sizes must not be empty");
    }
    long double bid_total = 0.0L;
    long double ask_total = 0.0L;
    for (const auto value : bids) bid_total += static_cast<long double>(value);
    for (const auto value : asks) ask_total += static_cast<long double>(value);
    const long double total = bid_total + ask_total;
    if (total <= 0.0L) {
        throw std::invalid_argument("at least one book side must have positive size");
    }
    return static_cast<double>((bid_total - ask_total) / total);
}
}  // namespace

PYBIND11_MODULE(_native, module) {
    module.doc() = "NERITH ALGO native numerical primitives";
    module.def("version", [] { return std::string("0.1.0"); });
    module.def("book_imbalance", &book_imbalance,
               py::arg("bid_sizes"), py::arg("ask_sizes"),
               "Compute normalized top-of-book depth imbalance from integer sizes.");
}
