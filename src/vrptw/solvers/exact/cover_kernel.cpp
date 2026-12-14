// Integer-only branch and bound over a threshold-complete set of ordered routes.
// Each subproblem is a set of unserved customers, with a remaining fleet limit.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <stdexcept>
#include <unordered_map>
#include <vector>

namespace {
using I = std::int64_t;
using Mask = __uint128_t;
using Clock = std::chrono::steady_clock;
using Callback = void (*)(int, int, const int *);
constexpr I Scale = 100000;
constexpr int Max = 101;
constexpr size_t MemoLimit = 600000;
struct Deadline {};
struct Hash {
    size_t operator()(Mask x) const {
        return size_t(x) ^ (size_t(x >> 64) * 0x9e3779b97f4a7c15ULL);
    }
};

int pop(Mask m) {
    return __builtin_popcountll(uint64_t(m)) + __builtin_popcountll(uint64_t(m >> 64));
}
int bit(Mask m) {
    return uint64_t(m) ? __builtin_ctzll(uint64_t(m)) : 64 + __builtin_ctzll(uint64_t(m >> 64));
}
struct Column {
    Mask set;
    I weight, customer_sum;
    int dist, load;
};
struct Cut { Mask set; I fee; };
struct Visit { int spent, cars; };

struct Cover {
    int n, cap, vehicles, upper, total_load = 0;
    double seconds;
    Clock::time_point begin = Clock::now();
    I nodes = 0, fleet, total_prices = 0;
    int solution[Max], demand[Max], order[Max];
    I price[Max];
    Callback report;
    std::vector<Cut> cuts;
    std::vector<Column> columns;
    std::vector<int> through[Max];
    std::unordered_map<Mask, Visit, Hash> memo;

    void check() const {
        if (std::chrono::duration<double>(Clock::now() - begin).count() >= seconds)
            throw Deadline{};
    }

    // Passage from greater than one still unserved member to at most one
    // releases the entire fee. No later route can earn this penalty again.
    I available_fees(Mask left) const {
        I value = 0;
        for (auto c : cuts) {
            Mask part = c.set & left;
            if (part & (part - 1)) value += c.fee;
        }
        return value;
    }

    void dive(Mask left, int k, int q, int cost, I p) {
        if ((++nodes & 511) == 0) check();
        if (cost >= upper || q > k * cap) return;
        if (left == 0) {
            check();
            upper = cost;
            report(cost, vehicles - k, solution);
            return;
        }
        if (!k) return;
        int least = (q + cap - 1) / cap;
        I bound = p - available_fees(left) + fleet * (fleet >= 0 ? least : std::min(k, pop(left)));
        I slack = (upper - 1 - cost) * Scale - bound;
        if (slack < 0) return;
        auto old = memo.find(left);
        if (old != memo.end()) {
            if (old->second.spent <= cost && old->second.cars >= k) return;
            old->second = {cost, k};
        } else if (memo.size() < MemoLimit) {
            memo.emplace(left, Visit{cost, k});
        }

        int pivot = -1;
        size_t count = columns.size() + 1;
        for (int h = 0; h < n; ++h) {
            int i = order[h];
            if (!(left & (Mask{1} << i))) continue;
            size_t eligible = 0;
            for (int idx : through[i]) {
                const auto &r = columns[idx];
                if (r.weight > slack) break;
                if ((left & r.set) != r.set || q - r.load > (k - 1) * cap) continue;
                if (++eligible >= count) break;
            }
            if (!eligible) return;
            if (eligible < count) {
                count = eligible;
                pivot = i;
                if (count == 1) break;
            }
        }
        for (int idx : through[pivot]) {
            const auto &r = columns[idx];
            if (r.weight > (upper - 1 - cost) * Scale - bound) break;
            if ((left & r.set) != r.set || q - r.load > (k - 1) * cap) continue;
            solution[vehicles - k] = idx;
            dive(left ^ r.set, k - 1, q - r.load, cost + r.dist, p - r.customer_sum);
        }
    }

    void initialize(const I *prices, const I *delta, const I *penalties, int ncuts,
                    const int *qty, const uint64_t *routes, int count) {
        fleet = prices[0];
        for (int i = 0; i < n; ++i) {
            price[i] = prices[i + 1] + delta[i];
            demand[i] = qty[i];
            total_prices += price[i];
            total_load += demand[i];
            order[i] = i;
        }
        for (int z = 0; z < ncuts; ++z, penalties += 4) {
            Mask mask = 0;
            for (int k = 0; k < 3; ++k) mask |= Mask{1} << (penalties[k] - 1);
            cuts.push_back({mask, penalties[3]});
        }
        columns.reserve(count);
        for (int idx = 0; idx < count; ++idx, routes += 3) {
            if ((idx & 4095) == 0) check();
            Mask m = routes[0] | (Mask(routes[1]) << 64);
            int cost = int(routes[2]);
            int q = 0;
            I p = 0;
            for (Mask b = m; b; b &= b - 1) {
                int i = bit(b);
                through[i].push_back(idx);
                q += demand[i];
                p += price[i];
            }
            I weight = cost * Scale - p + available_fees(m) - fleet;
            // After moving each nonpositive first-customer correction into the
            // customer price, even non-first customers can only increase weight.
            if (weight < 0) throw std::logic_error("Invalid route certificate");
            columns.push_back({m, weight, p, cost, q});
        }
        for (int i = 0; i < n; ++i) {
            check();
            auto &row = through[i];
            std::sort(row.begin(), row.end(), [&](int u, int v) {
                const auto &a = columns[u], &b = columns[v];
                if (a.weight != b.weight) return a.weight < b.weight;
                if (a.load != b.load) return a.load > b.load;
                return u < v;
            });
        }
        std::stable_sort(order, order + n, [&](int i, int j) {
            return through[i].size() < through[j].size();
        });
    }
};
} // namespace

extern "C" int cover(int n, int k, int cap, int target, const I *prices, const I *delta,
                     const I *cuts, int ncuts, const int *demand, const uint64_t *routes,
                     int count, double seconds, Callback report, I *stats) noexcept {
    try {
        if (n < 1 || n >= Max) return -1;
        Cover c;
        c.n = n;
        c.vehicles = k;
        c.cap = cap;
        c.upper = target + 1;
        c.seconds = seconds;
        c.report = report;
        bool done = false;
        try {
            c.initialize(prices, delta, cuts, ncuts, demand, routes, count);
            c.dive((Mask{1} << n) - 1, k, c.total_load, 0, c.total_prices);
            done = true;
        } catch (Deadline &) {}
        stats[0] = c.nodes;
        stats[1] = c.memo.size();
        stats[2] = c.upper;
        return int(done);
    } catch (...) { return -1; }
}
