#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <stdexcept>
#include <string>
#include <variant>
#include <utility>
#include <vector>
#include <mutex>

namespace autotrader {

struct QuoteEvent {
    std::string venue;
    std::string symbol;
    std::int64_t timestamp_ns{};
    std::uint64_t sequence{};
    double bid{};
    double ask{};
    std::uint64_t bid_size{};
    std::uint64_t ask_size{};
};

struct SignalEvent {
    std::string strategy;
    std::string symbol;
    std::int64_t timestamp_ns{};
    std::uint64_t sequence{};
    std::string side;
    double quantity{};
    double confidence{};
};

struct OrderParameters {
    std::string venue;
    std::string symbol;
    std::string side;
    std::string position_side;
    double quantity{};
    double price{};
    double leverage{1.0};
    double stop_loss{};
    double take_profit{};
};

inline void validate_quote(const QuoteEvent& q) {
    if (q.venue.empty() || q.symbol.empty())
        throw std::invalid_argument("quote venue and symbol are required");
    if (q.timestamp_ns <= 0 || q.sequence == 0)
        throw std::invalid_argument("quote timestamp and sequence must be positive");
    if (!std::isfinite(q.bid) || !std::isfinite(q.ask) || q.bid <= 0.0 || q.ask <= 0.0)
        throw std::invalid_argument("quote prices must be finite and positive");
    if (q.bid > q.ask)
        throw std::invalid_argument("quote bid cannot exceed ask");
    if (q.bid_size == 0 && q.ask_size == 0)
        throw std::invalid_argument("quote must contain positive size on at least one side");
}

inline void validate_signal(const SignalEvent& s) {
    if (s.strategy.empty() || s.symbol.empty())
        throw std::invalid_argument("signal strategy and symbol are required");
    if (s.timestamp_ns <= 0 || s.sequence == 0)
        throw std::invalid_argument("signal timestamp and sequence must be positive");
    if (s.side != "BUY" && s.side != "SELL" && s.side != "HOLD")
        throw std::invalid_argument("signal side must be BUY, SELL or HOLD");
    if (!std::isfinite(s.confidence) || s.confidence < 0.0 || s.confidence > 1.0)
        throw std::invalid_argument("signal confidence must be in [0, 1]");
    if (!std::isfinite(s.quantity) || s.quantity < 0.0 ||
        (s.side != "HOLD" && s.quantity <= 0.0))
        throw std::invalid_argument("signal quantity must be finite and positive unless HOLD");
}

inline void validate_order(const OrderParameters& o) {
    if (o.venue.empty() || o.symbol.empty())
        throw std::invalid_argument("order venue and symbol are required");
    if (o.side != "BUY" && o.side != "SELL")
        throw std::invalid_argument("order side must be BUY or SELL");
    if (o.position_side != "LONG" && o.position_side != "SHORT")
        throw std::invalid_argument("position_side must be LONG or SHORT");
    if (!std::isfinite(o.quantity) || o.quantity <= 0.0)
        throw std::invalid_argument("order quantity must be finite and positive");
    if (!std::isfinite(o.price) || o.price <= 0.0)
        throw std::invalid_argument("order price must be finite and positive");
    if (!std::isfinite(o.leverage) || o.leverage < 1.0 || o.leverage > 2.0)
        throw std::invalid_argument("leverage must be between 1x and 2x");
    if (o.stop_loss != 0.0 && (!std::isfinite(o.stop_loss) || o.stop_loss <= 0.0))
        throw std::invalid_argument("stop_loss must be zero or finite and positive");
    if (o.take_profit != 0.0 && (!std::isfinite(o.take_profit) || o.take_profit <= 0.0))
        throw std::invalid_argument("take_profit must be zero or finite and positive");
    if (o.position_side == "LONG") {
        if (o.stop_loss != 0.0 && o.stop_loss >= o.price)
            throw std::invalid_argument("LONG stop_loss must be below entry price");
        if (o.take_profit != 0.0 && o.take_profit <= o.price)
            throw std::invalid_argument("LONG take_profit must be above entry price");
    } else {
        if (o.stop_loss != 0.0 && o.stop_loss <= o.price)
            throw std::invalid_argument("SHORT stop_loss must be above entry price");
        if (o.take_profit != 0.0 && o.take_profit >= o.price)
            throw std::invalid_argument("SHORT take_profit must be below entry price");
    }
}

using MarketEvent = std::variant<QuoteEvent, SignalEvent>;

class StreamProcessor {
public:
    explicit StreamProcessor(std::size_t capacity = 4096) : capacity_(capacity) {
        if (capacity_ == 0) throw std::invalid_argument("capacity must be positive");
    }

    bool push_quote(const QuoteEvent& quote) {
        validate_quote(quote);
        return push(MarketEvent{quote});
    }

    bool push_signal(const SignalEvent& signal) {
        validate_signal(signal);
        return push(MarketEvent{signal});
    }

    std::size_t push_quotes(const std::vector<QuoteEvent>& quotes) {
        for (const auto& quote : quotes) validate_quote(quote);
        std::lock_guard<std::mutex> lock(mutex_);
        const std::size_t available = capacity_ - queue_.size();
        const std::size_t accepted = quotes.size() < available ? quotes.size() : available;
        for (std::size_t i = 0; i < accepted; ++i) queue_.emplace_back(quotes[i]);
        dropped_ += static_cast<std::uint64_t>(quotes.size() - accepted);
        return accepted;
    }

    std::size_t push_signals(const std::vector<SignalEvent>& signals) {
        for (const auto& signal : signals) validate_signal(signal);
        std::lock_guard<std::mutex> lock(mutex_);
        const std::size_t available = capacity_ - queue_.size();
        const std::size_t accepted = signals.size() < available ? signals.size() : available;
        for (std::size_t i = 0; i < accepted; ++i) queue_.emplace_back(signals[i]);
        dropped_ += static_cast<std::uint64_t>(signals.size() - accepted);
        return accepted;
    }

    std::vector<MarketEvent> drain(std::size_t max_items = 0) {
        std::lock_guard<std::mutex> lock(mutex_);
        const std::size_t count = max_items == 0 || max_items > queue_.size()
            ? queue_.size() : max_items;
        std::vector<MarketEvent> result;
        result.reserve(count);
        for (std::size_t i = 0; i < count; ++i) {
            result.push_back(std::move(queue_.front()));
            queue_.pop_front();
        }
        return result;
    }

    std::size_t size() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return queue_.size();
    }

    std::uint64_t dropped() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return dropped_;
    }

private:
    bool push(MarketEvent event) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (queue_.size() >= capacity_) {
            ++dropped_;
            return false;
        }
        queue_.push_back(std::move(event));
        return true;
    }

    const std::size_t capacity_;
    mutable std::mutex mutex_;
    std::deque<MarketEvent> queue_;
    std::uint64_t dropped_{0};
};

}  // namespace autotrader
