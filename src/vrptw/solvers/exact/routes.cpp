// Exact elementary-route pricing for Solomon C1, 10 to 100 customers.
// No depot or customer coordinates, target costs or CP solutions are passed in.
#include <algorithm>
#include <iterator>
#include <utility>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <unordered_map>
#include <vector>
using namespace std;
using Mask = __uint128_t;
struct Hash {
    size_t operator()(Mask v) const {
        uint64_t x = uint64_t(v), y = uint64_t(v>>64);
        return x ^ (y + 0x9e3779b97f4a7c15ULL + (x<<6) + (x>>2));
    }
};
int first(Mask mask) {
    return uint64_t(mask) ? __builtin_ctzll(uint64_t(mask))+1 : 65+__builtin_ctzll(uint64_t(mask>>64));
}
constexpr int MaxN = 100, Scale = 1000, Neighbors = 7, Inf = 100000000;
constexpr int Memories = 1 << Neighbors;
int N;
int demand[MaxN+1], ready[MaxN+1], due[MaxN+1], price[MaxN+1];
int distance_arc[MaxN+1][MaxN+1], reduced_arc[MaxN+1][MaxN+1];
int horizon, capacity, bonus, cutoff, mode;
int memo[MaxN+1][Memories][21][14];
int near_node[MaxN+1][Neighbors], transfer[MaxN+1][Memories][MaxN+1];
int slots_after[MaxN+1][14][MaxN+1];
struct Label { int finish, cost; };
struct Column { int cost; vector<int> route; };
unordered_map<Mask,vector<Label>,Hash> labels;
unordered_map<Mask,Column,Hash> columns;
uint64_t visits=0;
vector<int> route;
Mask bit(int j) { return Mask{1} << (j-1); }

void prepare() {
    for (int i=0; i<=N; ++i) {
        vector<int> neighbors;
        for (int j=1; j<=N; ++j) if (i!=j) neighbors.push_back(j);
        sort(neighbors.begin(),neighbors.end(),[&](int l,int r) {
            return make_pair(distance_arc[i][l],l)<make_pair(distance_arc[i][r],r);
        });
        copy_n(neighbors.begin(),Neighbors,near_node[i]);
        // A bucket contains all finish times with the same number of 90-unit
        // services still possible. Use its earliest time to relax the windows.
        for (int slots=0; slots<=13; ++slots) {
            int earliest = max(0,horizon-(slots+1)*90+1);
            for (int j=1; j<=N; ++j) {
                int start=max(ready[j],earliest+distance_arc[i][j]);
                slots_after[i][slots][j]=start>due[j] || start+90>horizon
                    ? -1 : min(slots-1,(horizon-start-90)/90);
            }
        }
    }
    // An auxiliary walk forgets some visited nodes, so its shortest possible
    // completion is a lower bound for an elementary route.
    for (int i=0; i<=N; ++i) for (int mask=0; mask<Memories; ++mask) {
        Mask taken=i?bit(i):0;
        for (int k=0; k<Neighbors; ++k) if (mask&(1<<k)) taken|=bit(near_node[i][k]);
        for (int j=1; j<=N; ++j) {
            int target=0;
            for (int k=0; k<Neighbors; ++k) if (taken&bit(near_node[j][k])) target|=1<<k;
            transfer[i][mask][j]=(taken&bit(j))?-1:target;
        }
    }
    for (auto& x:memo) for (auto& y:x) for (auto& w:y) fill(begin(w),end(w),Inf);
}

int completion(int i,int mask,int cap,int slots) {
    auto& value=memo[i][mask][cap][slots];
    if (value!=Inf) return value;
    value=distance_arc[i][0]*Scale;
    if (slots>0 && cap>0) for (int j=1; j<=N; ++j) {
        int target=transfer[i][mask][j], next=slots_after[i][slots][j];
        if (target<0 || next<0 || demand[j]>cap) continue;
        value=min(value,reduced_arc[i][j]+completion(j,target,cap-demand[j],next));
    }
    return value;
}

bool dominated(int i,Mask seen,int finish,int cost) {
    auto& state=labels[(seen<<7)|i];
    for (const auto& lab:state) if (lab.finish<=finish && lab.cost<=cost) return true;
    state.erase(remove_if(state.begin(),state.end(),[&](auto x) {
        return x.finish>=finish && x.cost>=cost;
    }),state.end());
    state.push_back({finish,cost});
    return false;
}

void extend(int i,Mask seen,int cap,int finish,int cost,int reduced,Mask allowed) {
    // Only intermediate rounds may stop early, and only after finding violations.
    if (mode==1 && columns.size()>=700) return;
    if (++visits>45000000 || labels.size()>2200000 || columns.size()>600000) {
        cerr<<"state cap reached, no certificate"<<endl;
        exit(3);
    }
    if (i) {
        if (dominated(i,seen,finish,cost)) return;
        int home=distance_arc[i][0];
        if (finish+home<=horizon && (mode==0 || reduced+home*Scale<=cutoff)) {
            auto it=columns.find(seen);
            if (it==columns.end() || it->second.cost>cost+home) columns[seen]={cost+home,route};
        }
    }
    Mask todo=allowed&~seen;
    while (todo) {
        int j=first(todo);
        todo^=bit(j);
        if (demand[j]>cap) continue;
        int start=max(finish+distance_arc[i][j],ready[j]);
        int next=start+90;
        if (start>due[j] || next>horizon) continue;
        int nr=reduced+reduced_arc[i][j];
        Mask now=seen|bit(j);
        if (mode!=0) {
            int mask=0;
            for (int k=0; k<Neighbors; ++k) if (now&bit(near_node[j][k])) mask|=1<<k;
            if (nr+completion(j,mask,cap-demand[j],(horizon-next)/90)>cutoff) continue;
        }
        route.push_back(j);
        extend(j,now,cap-demand[j],next,cost+distance_arc[i][j],nr,allowed);
        route.pop_back();
    }
}

int main() {
    ios::sync_with_stdio(false);

    cin>>horizon>>capacity>>mode>>bonus>>cutoff>>N;
    if (!cin || N<10 || N>MaxN) return 2;
    if (horizon!=1236 || capacity!=200 || mode<0 || mode>2) return 2;
    for (int i=1; i<=N; ++i) {
        int service;
        cin>>ready[i]>>due[i]>>service>>demand[i]>>price[i];
        if (!cin || demand[i]<=0 || demand[i]%10!=0 || service!=90) return 2;
        demand[i]/=10;
    }
    for (int i=0; i<=N; ++i) for (int j=0; j<=N; ++j) {
        cin>>distance_arc[i][j];
        reduced_arc[i][j]=distance_arc[i][j]*Scale-price[j];
    }
    if (!cin) return 2;
    if (mode==0) {
        // Geographic groups are only a source of initial feasible columns.
        int count;
        if (!(cin>>count) || count<=0 || count>N) return 2;
        while (count--) {
            Mask allowed=0;
            int length, node;
            if (!(cin>>length) || length<=0 || length>N) return 2;
            while (length--) {
                cin>>node;
                if (!cin || node<1 || node>N) return 2;
                allowed|=bit(node);
            }
            if (!cin) return 2;
            labels.clear();
            extend(0,0,capacity/10,0,0,0,allowed);
        }
    } else {
        prepare();
        extend(0,0,capacity/10,0,0,-bonus,(Mask{1}<<N)-1);
    }
    cout<<columns.size()<<"\n";
    for (auto& [m,col]:columns) {
        cout<<uint64_t(m>>64)<<" "<<uint64_t(m)<<" "<<col.cost;
        for (int node:col.route) cout<<" "<<node;
        cout<<"\n";
    }
}
