#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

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

struct BarEvent {
    std::string venue;
    std::string symbol;
    std::int64_t timestamp_ns{};
    std::uint64_t sequence{};
    // Decimal strings preserve exchange precision across the Python/C++ boundary.
    std::string open;
    std::string high;
    std::string low;
    std::string close;
    std::string volume;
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

inline bool valid_decimal_text(const std::string& value, bool allow_zero) {
    if (value.empty()) return false;
    std::size_t i = 0;
    if (value[i] == '+') ++i;
    if (i == value.size() || value[i] == '-') return false;

    bool has_digit = false;
    bool has_nonzero = false;
    while (i < value.size() && value[i] >= '0' && value[i] <= '9') {
        has_digit = true;
        has_nonzero = has_nonzero || value[i] != '0';
        ++i;
    }
    if (i < value.size() && value[i] == '.') {
        ++i;
        while (i < value.size() && value[i] >= '0' && value[i] <= '9') {
            has_digit = true;
            has_nonzero = has_nonzero || value[i] != '0';
            ++i;
        }
    }
    if (!has_digit) return false;
    if (i < value.size() && (value[i] == 'e' || value[i] == 'E')) {
        ++i;
        if (i < value.size() && (value[i] == '+' || value[i] == '-')) ++i;
        const std::size_t exponent_start = i;
        while (i < value.size() && value[i] >= '0' && value[i] <= '9') ++i;
        if (i == exponent_start) return false;
    }
    return i == value.size() && (allow_zero || has_nonzero);
}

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

struct DecimalTextParts {
    std::string digits;
    std::int64_t decimal_point{};
};

inline DecimalTextParts normalize_positive_decimal_text(const std::string& value) {
    const auto exponent_pos = value.find_first_of("eE");
    std::string mantissa = value.substr(0, exponent_pos);
    if (!mantissa.empty() && mantissa.front() == '+') mantissa.erase(0, 1);
    const std::string exponent_text = exponent_pos == std::string::npos
        ? std::string{} : value.substr(exponent_pos + 1);
    const auto decimal_pos = mantissa.find('.');
    const std::string integer_part = mantissa.substr(0, decimal_pos);
    const std::string fractional_part = decimal_pos == std::string::npos
        ? std::string{} : mantissa.substr(decimal_pos + 1);

    std::int64_t exponent = 0;
    if (!exponent_text.empty()) {
        std::size_t index = 0;
        bool negative = false;
        if (exponent_text[index] == '+' || exponent_text[index] == '-') {
            negative = exponent_text[index] == '-';
            ++index;
        }
        constexpr std::int64_t exponent_cap = 1000000000;
        for (; index < exponent_text.size(); ++index) {
            const auto digit = static_cast<std::int64_t>(exponent_text[index] - '0');
            if (exponent < exponent_cap) {
                exponent = exponent > (exponent_cap - digit) / 10
                    ? exponent_cap : exponent * 10 + digit;
            }
        }
        if (negative) exponent = -exponent;
    }

    std::string digits = integer_part + fractional_part;
    std::int64_t point = static_cast<std::int64_t>(integer_part.size()) + exponent;
    const auto first_nonzero = digits.find_first_not_of('0');
    if (first_nonzero == std::string::npos) return {"0", 1};
    point -= static_cast<std::int64_t>(first_nonzero);
    digits.erase(0, first_nonzero);
    while (digits.size() > 1 && digits.back() == '0') digits.pop_back();
    return {digits, point};
}

inline int compare_positive_decimal_text(
    const std::string& left, const std::string& right
) {
    const auto a = normalize_positive_decimal_text(left);
    const auto b = normalize_positive_decimal_text(right);
    if (a.digits == "0" || b.digits == "0") {
        if (a.digits == b.digits) return 0;
        return a.digits == "0" ? -1 : 1;
    }
    if (a.decimal_point != b.decimal_point)
        return a.decimal_point < b.decimal_point ? -1 : 1;
    const auto width = a.digits.size() > b.digits.size()
        ? a.digits.size() : b.digits.size();
    for (std::size_t i = 0; i < width; ++i) {
        const char a_digit = i < a.digits.size() ? a.digits[i] : '0';
        const char b_digit = i < b.digits.size() ? b.digits[i] : '0';
        if (a_digit != b_digit) return a_digit < b_digit ? -1 : 1;
    }
    return 0;
}

inline void validate_bar(const BarEvent& bar) {
    if (bar.venue.empty() || bar.symbol.empty())
        throw std::invalid_argument("bar venue and symbol are required");
    if (bar.timestamp_ns <= 0 || bar.sequence == 0)
        throw std::invalid_argument("bar timestamp and sequence must be positive");
    if (!valid_decimal_text(bar.open, false) || !valid_decimal_text(bar.high, false) ||
        !valid_decimal_text(bar.low, false) || !valid_decimal_text(bar.close, false) ||
        !valid_decimal_text(bar.volume, true))
        throw std::invalid_argument("OHLC prices must be positive decimal strings and volume non-negative");
    if (compare_positive_decimal_text(bar.high, bar.open) < 0 ||
        compare_positive_decimal_text(bar.high, bar.close) < 0 ||
        compare_positive_decimal_text(bar.high, bar.low) < 0 ||
        compare_positive_decimal_text(bar.low, bar.open) > 0 ||
        compare_positive_decimal_text(bar.low, bar.close) > 0)
        throw std::invalid_argument("bar high must be >= open, close, and low; low must be <= open and close");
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

using MarketEvent = std::variant<QuoteEvent, BarEvent, SignalEvent>;

class StreamProcessor {
public:
    explicit StreamProcessor(std::size_t capacity = 4096) : capacity_(capacity) {
        if (capacity_ == 0) throw std::invalid_argument("capacity must be positive");
    }

    bool push_quote(const QuoteEvent& quote) {
        validate_quote(quote);
        return push(MarketEvent{quote});
    }

    bool push_bar(const BarEvent& bar) {
        validate_bar(bar);
        return push(MarketEvent{bar});
    }

    bool push_signal(const SignalEvent& signal) {
        validate_signal(signal);
        return push(MarketEvent{signal});
    }

    std::size_t push_quotes(const std::vector<QuoteEvent>& quotes) {
        for (const auto& quote : quotes) validate_quote(quote);
        return push_batch(quotes);
    }

    std::size_t push_bars(const std::vector<BarEvent>& bars) {
        for (const auto& bar : bars) validate_bar(bar);
        return push_batch(bars);
    }

    std::size_t push_signals(const std::vector<SignalEvent>& signals) {
        for (const auto& signal : signals) validate_signal(signal);
        return push_batch(signals);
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
    template <typename T>
    std::size_t push_batch(const std::vector<T>& events) {
        std::lock_guard<std::mutex> lock(mutex_);
        const std::size_t available = capacity_ - queue_.size();
        const std::size_t accepted = events.size() < available ? events.size() : available;
        for (std::size_t i = 0; i < accepted; ++i) queue_.emplace_back(events[i]);
        dropped_ += static_cast<std::uint64_t>(events.size() - accepted);
        return accepted;
    }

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
