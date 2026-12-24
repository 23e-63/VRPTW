// Long-horizon primal refinement. Only supplies complete feasible upper bounds.
// No route from this routine is used as an optimality certificate.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <numeric>
#include <random>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;
using Route = std::vector<int>;
using Fleet = std::vector<Route>;
using Offer = void (*)(int, int, const int *);
constexpr int N = 101;
constexpr int Infinity = 1000000000;

struct Repair {
    int n, k, cap, a[N], b[N], s[N], q[N], d[N][N];
    std::mt19937 random;
    int pick(int size) { return int(random() % unsigned(size)); }

    int price(const Route &r) const {
        int when = a[0], i = 0, load = 0, dist = 0;
        for (int j : r) {
            when = std::max(when + d[i][j], a[j]);
            load += q[j];
            if (when > b[j] || load > cap) return Infinity;
            when += s[j];
            dist += d[i][j];
            i = j;
        }
        return when + d[i][0] > b[0] ? Infinity : dist + d[i][0];
    }

    int score(const Fleet &x) const {
        int total = 0;
        for (const auto &r : x) {
            int v = price(r);
            if (v >= Infinity) return Infinity;
            total += v;
        }
        return total;
    }

    void polish(Route &r) const {
        // A symmetric 2-opt delta only proposes moves. Check time and cost in full.
        for (int rep = 0; rep < 8; ++rep) {
            int c = price(r);
            bool improved = false;
            for (int h = 0; h < int(r.size()); ++h) {
                int u = h ? r[h-1] : 0;
                for (int j = h+1; j < int(r.size()); ++j) {
                    int v = j+1 == int(r.size()) ? 0 : r[j+1];
                    if (d[u][r[j]] + d[r[h]][v] >= d[u][r[h]] + d[r[j]][v]) continue;
                    std::reverse(r.begin()+h,r.begin()+j+1);
                    int alt = price(r);
                    if (alt < c) { c = alt; improved = true; }
                    else std::reverse(r.begin()+h,r.begin()+j+1);
                }
            }
            if (!improved) break;
        }
    }

    struct Choice {
        int delta = Infinity, second = Infinity, idx = -1, pos = -1;
        void add(int c, int i, int h) {
            if (c < delta) {
                second = delta; delta = c; idx = i; pos = h;
            } else if (c < second) second = c;
        }
    };

    // Test insertions using the earliest prefix and latest suffix of each route.
    void candidates(const Route &r, int row, const Route &missing, Choice *best) {
        int early[N], latest[N], m = int(r.size()), load = 0;
        early[0] = a[0];
        latest[m] = b[0];
        for (int h = 0; h < m; ++h) {
            int i = r[h];
            early[h+1] = std::max(a[i],early[h]+d[h ? r[h-1] : 0][i])+s[i];
            load += q[i];
        }
        for (int h = m-1; h >= 0; --h) {
            int i = r[h];
            latest[h] = std::min(b[i],latest[h+1]-d[i][h+1<m ? r[h+1] : 0]-s[i]);
        }
        for (int i : missing) if (load + q[i] <= cap) {
            for (int h = 0; h <= m; ++h) {
                int u = h ? r[h-1] : 0, v = h<m ? r[h] : 0;
                int t = std::max(early[h]+d[u][i],a[i]);
                if (t<=b[i] && t+s[i]+d[i][v]<=latest[h])
                    best[i].add(d[u][i]+d[i][v]-d[u][v], row, h);
            }
        }
    }

    bool perturb(Fleet &x) {
        int anchor = 1+pick(n), mode = pick(4), count = std::min(n,3+pick(16));
        std::vector<std::pair<int,int>> order;
        for (int i = 1; i <= n; ++i) {
            int key = d[anchor][i]+pick(8);
            if (mode == 1) key = pick(1000);
            if (mode == 2) key += std::abs(a[i]-a[anchor])/12;
            if (mode == 3) key += std::abs(b[i]-b[anchor])/15;
            order.emplace_back(key,i);
        }
        std::partial_sort(order.begin(),order.begin()+count,order.end());
        Route missing;
        bool drop[N] = {};
        for (int j=0; j<count; ++j) {
            missing.push_back(order[j].second);
            drop[order[j].second] = true;
        }
        for (Route &r : x)
            r.erase(std::remove_if(r.begin(),r.end(),[&](int i){return drop[i];}),r.end());
        x.erase(std::remove_if(x.begin(),x.end(),[](const Route &r){return r.empty();}),x.end());
        const int noise = pick(5);
        while (!missing.empty()) {
            Choice best[N];
            for (int u=0; u<int(x.size()); ++u) candidates(x[u],u,missing,best);
            if (int(x.size())<k) candidates({},int(x.size()),missing,best);
            int rank=-Infinity, at=-1;
            for (int h=0; h<int(missing.size()); ++h) {
                Choice &c = best[missing[h]];
                if (c.idx==-1) return false;
                int key = std::min(500,c.second-c.delta)+pick(noise*3+1);
                if (key>rank) { rank=key; at=h; }
            }
            int i = missing[at];
            const Choice &c = best[i];
            if (c.idx==int(x.size())) x.emplace_back();
            x[c.idx].insert(x[c.idx].begin()+c.pos,i);
            missing.erase(missing.begin()+at);
        }
        for (auto &r : x) polish(r);
        return true;
    }

    int run(Fleet x, int steps, double seconds, Offer offer) {
        auto start=Clock::now();
        int best=score(x), current=best;
        Fleet elite=x;
        int it=0;
        for (; it<steps; ++it) {
            if (std::chrono::duration<double>(Clock::now()-start).count() >= seconds) break;
            if (!(it%250)) { x=elite; current=best; }
            Fleet y=x;
            if (!perturb(y)) continue;
            int z=score(y);
            if (z<best) {
                elite=y;
                best=z;
                Route flat;
                for (const auto &r : y) {
                    flat.insert(flat.end(),r.begin(),r.end());
                    flat.push_back(0);
                }
                offer(z,int(flat.size()),flat.data());
            }
            if (z<=current || z<=best+(250-it%250)/18) {
                x=std::move(y);
                current=z;
            }
        }
        return it;
    }
};
} // namespace

extern "C" int improve(int n, int k, const int *data, const int *paths, int length,
                       int seed, int iterations, double seconds, Offer offer) noexcept {
    try {
        if (n<1 || n>=N || k<1 || k>n) return -1;
        Repair r;
        r.n=n; r.k=k; r.cap=*data++; r.random.seed(unsigned(seed));
        for (int i=0; i<=n; ++i) {
            r.a[i]=*data++; r.b[i]=*data++; r.s[i]=*data++; r.q[i]=*data++;
        }
        for (int i=0; i<=n; ++i)
            for (int j=0; j<=n; ++j) r.d[i][j]=*data++;
        Fleet x;
        Route path;
        for (int h=0; h<length; ++h) {
            if (paths[h]) path.push_back(paths[h]);
            else { x.push_back(path); path.clear(); }
        }
        return r.run(x,iterations,seconds,offer);
    } catch (...) { return -1; }
}
