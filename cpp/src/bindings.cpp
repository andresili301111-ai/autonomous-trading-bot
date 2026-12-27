#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "market_core.hpp"

namespace py = pybind11;
using namespace autotrader;

namespace {
double book_imbalance(const std::vector<std::uint64_t>& bids,
                      const std::vector<std::uint64_t>& asks) {
    if (bids.empty() || asks.empty())
        throw std::invalid_argument("bid_sizes and ask_sizes must not be empty");
    long double bid_total = 0.0L;
    long double ask_total = 0.0L;
    for (const auto value : bids) bid_total += static_cast<long double>(value);
    for (const auto value : asks) ask_total += static_cast<long double>(value);
    const long double total = bid_total + ask_total;
    if (total <= 0.0L)
        throw std::invalid_argument("at least one book side must have positive size");
    return static_cast<double>((bid_total - ask_total) / total);
}
}

PYBIND11_MODULE(_native, module) {
    module.doc() = "Autotrader C++17 market and stream core";
    module.def("version", [] { return std::string("0.3.0"); });
    module.def("book_imbalance", &book_imbalance,
               py::arg("bid_sizes"), py::arg("ask_sizes"));

    py::class_<QuoteEvent>(module, "QuoteEvent")
        .def(py::init<>())
        .def_readwrite("venue", &QuoteEvent::venue)
        .def_readwrite("symbol", &QuoteEvent::symbol)
        .def_readwrite("timestamp_ns", &QuoteEvent::timestamp_ns)
        .def_readwrite("sequence", &QuoteEvent::sequence)
        .def_readwrite("bid", &QuoteEvent::bid)
        .def_readwrite("ask", &QuoteEvent::ask)
        .def_readwrite("bid_size", &QuoteEvent::bid_size)
        .def_readwrite("ask_size", &QuoteEvent::ask_size);

    py::class_<BarEvent>(module, "BarEvent")
        .def(py::init<>())
        .def_readwrite("venue", &BarEvent::venue)
        .def_readwrite("symbol", &BarEvent::symbol)
        .def_readwrite("timestamp_ns", &BarEvent::timestamp_ns)
        .def_readwrite("sequence", &BarEvent::sequence)
        .def_readwrite("open", &BarEvent::open)
        .def_readwrite("high", &BarEvent::high)
        .def_readwrite("low", &BarEvent::low)
        .def_readwrite("close", &BarEvent::close)
        .def_readwrite("volume", &BarEvent::volume);

    py::class_<SignalEvent>(module, "SignalEvent")
        .def(py::init<>())
        .def_readwrite("strategy", &SignalEvent::strategy)
        .def_readwrite("symbol", &SignalEvent::symbol)
        .def_readwrite("timestamp_ns", &SignalEvent::timestamp_ns)
        .def_readwrite("sequence", &SignalEvent::sequence)
        .def_readwrite("side", &SignalEvent::side)
        .def_readwrite("quantity", &SignalEvent::quantity)
        .def_readwrite("confidence", &SignalEvent::confidence);

    py::class_<OrderParameters>(module, "OrderParameters")
        .def(py::init<>())
        .def_readwrite("venue", &OrderParameters::venue)
        .def_readwrite("symbol", &OrderParameters::symbol)
        .def_readwrite("side", &OrderParameters::side)
        .def_readwrite("position_side", &OrderParameters::position_side)
        .def_readwrite("quantity", &OrderParameters::quantity)
        .def_readwrite("price", &OrderParameters::price)
        .def_readwrite("leverage", &OrderParameters::leverage)
        .def_readwrite("stop_loss", &OrderParameters::stop_loss)
        .def_readwrite("take_profit", &OrderParameters::take_profit);

    module.def("validate_order", &validate_order);
    module.def("validate_quote", &validate_quote);
    module.def("validate_bar", &validate_bar);
    module.def("validate_signal", &validate_signal);

    py::class_<StreamProcessor>(module, "StreamProcessor")
        .def(py::init<std::size_t>(), py::arg("capacity") = 4096)
        .def("push_quote", &StreamProcessor::push_quote, py::call_guard<py::gil_scoped_release>())
        .def("push_bar", &StreamProcessor::push_bar, py::call_guard<py::gil_scoped_release>())
        .def("push_signal", &StreamProcessor::push_signal, py::call_guard<py::gil_scoped_release>())
        .def("push_quotes", &StreamProcessor::push_quotes, py::call_guard<py::gil_scoped_release>())
        .def("push_bars", &StreamProcessor::push_bars, py::call_guard<py::gil_scoped_release>())
        .def("push_signals", &StreamProcessor::push_signals, py::call_guard<py::gil_scoped_release>())
        .def("size", &StreamProcessor::size, py::call_guard<py::gil_scoped_release>())
        .def("dropped", &StreamProcessor::dropped, py::call_guard<py::gil_scoped_release>())
        .def("drain", [](StreamProcessor& processor, std::size_t max_items) {
            py::list output;
            for (const auto& event : processor.drain(max_items)) {
                py::dict item;
                if (const auto* quote = std::get_if<QuoteEvent>(&event)) {
                    item["type"] = "quote";
                    item["venue"] = quote->venue;
                    item["symbol"] = quote->symbol;
                    item["timestamp_ns"] = quote->timestamp_ns;
                    item["sequence"] = quote->sequence;
                    item["bid"] = quote->bid;
                    item["ask"] = quote->ask;
                    item["bid_size"] = quote->bid_size;
                    item["ask_size"] = quote->ask_size;
                } else if (const auto* bar = std::get_if<BarEvent>(&event)) {
                    item["type"] = "bar";
                    item["venue"] = bar->venue;
                    item["symbol"] = bar->symbol;
                    item["timestamp_ns"] = bar->timestamp_ns;
                    item["sequence"] = bar->sequence;
                    item["open"] = bar->open;
                    item["high"] = bar->high;
                    item["low"] = bar->low;
                    item["close"] = bar->close;
                    item["volume"] = bar->volume;
                } else {
                    const auto& signal = std::get<SignalEvent>(event);
                    item["type"] = "signal";
                    item["strategy"] = signal.strategy;
                    item["symbol"] = signal.symbol;
                    item["timestamp_ns"] = signal.timestamp_ns;
                    item["sequence"] = signal.sequence;
                    item["side"] = signal.side;
                    item["quantity"] = signal.quantity;
                    item["confidence"] = signal.confidence;
                }
                output.append(std::move(item));
            }
            return output;
        }, py::arg("max_items") = 0);
}
