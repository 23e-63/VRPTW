// Integer route pricing and complete reduced-cost enumeration for a single instance.
// Compile as a shared library. The caller validates all shapes and integer ranges.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <limits>
#include <new>
#include <unordered_map>
#include <vector>

namespace {
using I = std::int64_t;
using Mask = __uint128_t;
using Clock = std::chrono::steady_clock;
constexpr int Max = 101;
constexpr I Inf = I{1} << 57;
constexpr I D = 100000;

struct Deadline {};
struct Full {};
struct MaskHash {
    size_t operator()(Mask mask) const {
        return size_t(mask) ^ (size_t(mask>>64)*0x9e3779b97f4a7c15ULL);
    }
};
struct Partial {};

struct Leg {
    int j, drive;
    I increment;
};

// Best two bounds with distinct next customers. Only the best's index matters.
struct Bounds {
    I low = Inf, alternate = Inf;
    int first = -1, second = -1;

    I excluding(int previous) const {
        return previous && previous == first ? alternate : low;
    }
    void offer(int j, I v) {
        if (v < low) {
            alternate = low;
            second = first;
            low = v;
            first = j;
        } else if (v < alternate) {
            alternate = v;
            second = j;
        }
    }
};

struct Penalty { Mask others; I amount; };

class Oracle {
    int n, cap, horizon;
    int ready[Max], due[Max], service[Max], quantity[Max], home[Max], outbound[Max];
    I reward[Max], trivial = 0;
    bool advancing = true;
    std::vector<Leg> edge[Max];
    std::vector<Penalty> fees[Max];
    std::vector<Bounds> tail;
    Clock::time_point start;
    double seconds;
    int *output, *cursor, *end;
    int nodes_per_first, expanded = 0;
    I limit, total = 0;
    int path[Max], best[Max], best_length, best_cost;
    bool all, walks, compact;
    std::unordered_map<Mask, int *, MaskHash> locations;

    Bounds &at(int i, int t) { return tail[i * (horizon + 1) + t]; }

    void clock_check() const {
        if (std::chrono::duration<double>(Clock::now() - start).count() >= seconds)
            throw Deadline{};
    }

    // Relax simplicity and capacity, drop nonnegative subset-row penalties. With
    // strictly advancing time this is a DAG. It includes EVERY elementary suffix.
    void build_bounds() {
        if (!advancing) return;
        tail.resize((n + 1) * (horizon + 1));
        for (int t = horizon; t >= 0; --t) {
            if ((t & 15) == 0) clock_check();
            for (int i = 1; i <= n; ++i) {
                if (t < ready[i] + service[i] || t > due[i] + service[i]) continue;
                auto &b = at(i, t);
                if (t + home[i] <= horizon) b.offer(0, D * home[i]);
                for (auto e : edge[i]) {
                    int j = e.j;
                    int begin = std::max(ready[j], t + e.drive);
                    int next = begin + service[j];
                    if (begin > due[j] || next > horizon) continue;
                    I after = at(j, next).excluding(i);
                    if (after < Inf) b.offer(j, e.increment + after);
                }
            }
        }
    }

    I suffix(int prev, int i, int t) {
        // Valid even on zero-service, co-located synthetic instances.
        return advancing ? at(i, t).excluding(prev) : trivial;
    }

    void emit(int cost, int length, const int *p) {
        if (end - cursor < 2 + length) throw Full{};
        *cursor++ = cost;
        *cursor++ = length;
        cursor = std::copy_n(p, length, cursor);
    }

    void record(Mask seen, int cost, int length) {
        if (compact) {
            auto inserted = locations.emplace(seen,cursor);
            if (!inserted.second) {
                int *row = inserted.first->second;
                if (row[0] > cost) {
                    row[0] = cost;
                    std::copy_n(path,length,row+2);
                }
                return;
            }
        }
        emit(cost,length,path);
    }

    void extend(int i, int t, int load, Mask seen, int length, int dist, I g) {
        if ((++total & 2047) == 0) clock_check();
        if (nodes_per_first && ++expanded > nodes_per_first) throw Partial{};
        path[length - 1] = i;
        if (t + home[i] <= horizon && g + D * home[i] <= limit) {
            if (all) {
                record(seen, dist + home[i], length);
            } else {
                best_cost = dist + home[i];
                best_length = length;
                std::copy_n(path, length, best);
                limit = g + D * home[i] - 1;
            }
        }
        for (auto e : edge[i]) {
            int j = e.j;
            Mask bit = Mask{1} << j;
            if ((seen & bit) || load + quantity[j] > cap) continue;
            int a = std::max(ready[j], t + e.drive);
            int u = a + service[j];
            if (a > due[j] || u > horizon) continue;
            I next = g + e.increment;
            I future = suffix(i, j, u);
            if (next + future > limit) continue;
            for (auto fee : fees[j]) {
                Mask intersect = fee.others & seen;
                if (intersect && !(intersect & (intersect - 1))) next += fee.amount;
            }
            if (next + future <= limit) {
                extend(j, u, load + quantity[j], seen | bit, length + 1, dist + e.drive, next);
            }
        }
    }

public:
    Oracle(int count, const int *data, const I *prices, const I *cut, int ncuts,
           int *out, int words, int enumerate, int node_limit, double time_limit)
        : n(count), start(Clock::now()), seconds(time_limit), output(out), cursor(out),
          end(out + words), nodes_per_first(node_limit), all(enumerate == 1 || enumerate == 3), walks(enumerate == 2), compact(enumerate == 3) {
        cap = *data++;
        for (int i = 0; i <= n; ++i) {
            ready[i] = *data++;
            due[i] = *data++;
            service[i] = *data++;
            quantity[i] = *data++;
            reward[i] = prices[i]; // slot 0 is the fleet multiplier
            if (i) trivial -= std::max<I>(0, reward[i]);
        }
        horizon = due[0];
        auto dist = [&](int i, int j) { return data[i * (n + 1) + j]; };
        for (int i = 1; i <= n; ++i) {
            home[i] = dist(i, 0);
            outbound[i] = dist(0, i);
            for (int j = 1; j <= n; ++j) {
                if (i == j || ready[i] + service[i] + dist(i,j) > due[j] ||
                    quantity[i] + quantity[j] > cap) continue;
                if (service[j] + dist(i, j) == 0) advancing = false;
                edge[i].push_back({j, dist(i, j), D * dist(i, j) - reward[j]});
            }
            std::stable_sort(edge[i].begin(), edge[i].end(),
                 [](Leg a, Leg b) { return a.drive < b.drive; });
        }
        for (int z = 0; z < ncuts; ++z, cut += 4) {
            Mask triple = (Mask{1} << cut[0]) | (Mask{1} << cut[1]) | (Mask{1} << cut[2]);
            for (int k = 0; k < 3; ++k)
                fees[cut[k]].push_back({triple ^ (Mask{1} << cut[k]), cut[3]});
        }
    }

    int run(const I *threshold, I *ret) {
        build_bounds();
        int when[Max] = {};
        I initial[Max] = {};
        for (int i = 1; i <= n; ++i) {
            int a = std::max(ready[i], ready[0] + outbound[i]);
            when[i] = a + service[i];
            initial[i] = D * outbound[i] - reward[i] - reward[0];
            ret[i] = 0;
            if (a > due[i] || when[i] > horizon || quantity[i] > cap) {
                when[i] = -1;
                continue;
            }
            ret[i] = std::min<I>(0, initial[i] + suffix(0, i, when[i]));
        }
        if (walks) {
            // Only used by the relaxed price generator. Each visit consumes
            // at least one unit of time. No such walk becomes a feasible hint.
            if (!advancing) return -2;
            int chain[4097];
            for (int i = 1; i <= n; ++i) if (ret[i] < 0) {
                int prev = 0, j = i, len = 0, t = when[i], cost = outbound[i];
                while (j != 0) {
                    if (len >= 4096 || t > horizon) return -2;
                    chain[len++] = j;
                    auto &b = at(j, t);
                    int next = (prev && prev == b.first) ? b.second : b.first;
                    if (next < 0 || next > n) return -2;
                    if (!next) cost += home[j];
                    else {
                        for (auto e : edge[j]) if (e.j == next) {
                            cost += e.drive;
                            t = std::max(t + e.drive, ready[next]) + service[next];
                            break;
                        }
                    }
                    prev = j;
                    j = next;
                }
                emit(cost, len, chain);
            }
            ret[0] = 0;
            ret[n+1] = 1;
            return int(cursor-output);
        }
        bool complete = true;
        try {
            for (int i = 1; i <= n; ++i) {
                clock_check();
                if (when[i] < 0) continue;
                limit = all ? threshold[i] : -1;
                if (initial[i] + suffix(0, i, when[i]) > limit) continue;
                best_length = expanded = 0;
                try {
                    extend(i, when[i], quantity[i], Mask{1} << i, 1, outbound[i], initial[i]);
                    if (!all) ret[i] = limit + 1;
                } catch (Partial &) {
                    complete = false; // the original relaxed lower bound remains valid
                }
                if (!all && best_length) emit(best_cost, best_length, best);
            }
        } catch (Deadline &) {
            complete = false;
        } catch (Full &) {
            complete = false;
        }
        ret[0] = total;
        ret[n + 1] = complete;
        return int(cursor - output);
    }
};
} // namespace

extern "C" int price(int n, const int *data, const I *prices, const I *fees,
                     int ncuts, const I *threshold, int *out, int words, I *ret,
                     int enumerate, int node_limit, double seconds) noexcept {
    static_assert(sizeof(int) == 4);
    try {
        if (n < 1 || n >= Max) return -2;
        Oracle solver(n, data, prices, fees, ncuts, out, words, enumerate, node_limit, seconds);
        return solver.run(threshold, ret);
    } catch (Deadline &) { return -1; }
      catch (...) { return -2; }
}
