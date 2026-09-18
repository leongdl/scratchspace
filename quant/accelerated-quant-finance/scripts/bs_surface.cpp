// Parameterized Black-Scholes surface generator, built on the upstream sample's
// own pricing header.
//
// The upstream binaries (BlackScholes_cpu/_gpu, pnl_cpu/_gpu) are benchmarks:
// they price a fixed, compile-time grid and print only timings. To sweep the
// dimensions a quant actually cares about -- moneyness, maturity, volatility --
// and to get the VALUES out rather than a wall clock, this driver reuses
// BSM.hpp's black_scholes() over a grid whose bounds come from argv.
//
// It stays faithful to the sample's point: the grid is evaluated with
// std::for_each(std::execution::par_unseq, ...), so the same source compiles to
// a multicore CPU binary or a GPU binary by changing one nvc++ flag, exactly as
// BlackScholes_stdpar.hpp does.
//
// One slice (one volatility) per invocation, written as CSV. That is the unit a
// sweep task owns.
//
//   bs_surface --vol 0.20 --out slice.csv
//   bs_surface --spot 100 --rate 0.02 --vol 0.35 --cp put \
//              --moneyness 0.7:1.3:61 --maturity 0.02:2.0:48 --out slice.csv
//
// Ranges are min:max:steps. Output columns:
//   moneyness,strike,maturity,vol,price,delta,gamma,vega,theta,vanna,volga

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <execution>
#include <numeric>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "greek.hpp"
#include "BSM.hpp"

namespace {

struct Axis {
    double min = 0.0;
    double max = 1.0;
    int steps = 2;

    // Guard against a single-step axis dividing by zero: one step means "just
    // evaluate at min", which is a legitimate way to take a 1D slice.
    [[nodiscard]] double at(int i) const {
        return steps <= 1 ? min : min + (max - min) * (double(i) / double(steps - 1));
    }
};

[[noreturn]] void die(std::string_view message) {
    std::fprintf(stderr, "bs_surface: %s\n", std::string(message).c_str());
    std::exit(2);
}

double to_double(std::string_view text, std::string_view what) {
    // from_chars for double is not universally available in libstdc++ 11, so
    // strtod with explicit end checking, which is exact for the CSV-ish input
    // this takes.
    std::string owned(text);
    char* end = nullptr;
    const double value = std::strtod(owned.c_str(), &end);
    if (end == owned.c_str() || *end != '\0') {
        die(std::string("could not parse ") + std::string(what) + " from '" + owned + "'");
    }
    return value;
}

int to_int(std::string_view text, std::string_view what) {
    std::string owned(text);
    char* end = nullptr;
    const long value = std::strtol(owned.c_str(), &end, 10);
    if (end == owned.c_str() || *end != '\0') {
        die(std::string("could not parse ") + std::string(what) + " from '" + owned + "'");
    }
    return static_cast<int>(value);
}

// "min:max:steps"
Axis parse_axis(std::string_view spec, std::string_view what) {
    const auto first = spec.find(':');
    const auto second = spec.find(':', first == std::string_view::npos ? 0 : first + 1);
    if (first == std::string_view::npos || second == std::string_view::npos) {
        die(std::string(what) + " must be min:max:steps, got '" + std::string(spec) + "'");
    }
    Axis axis;
    axis.min = to_double(spec.substr(0, first), what);
    axis.max = to_double(spec.substr(first + 1, second - first - 1), what);
    axis.steps = to_int(spec.substr(second + 1), what);
    if (axis.steps < 1) {
        die(std::string(what) + " needs at least 1 step");
    }
    return axis;
}

}  // namespace

int main(int argc, char** argv) {
    double spot = 100.0;
    double rate = 0.02;
    double vol = 0.20;
    int cp = 1;  // CALL; -1 is PUT
    Axis moneyness{0.70, 1.30, 61};
    Axis maturity{0.02, 2.00, 48};
    std::string out_path;

    for (int i = 1; i < argc; ++i) {
        const std::string_view arg(argv[i]);
        auto next = [&](std::string_view what) -> std::string_view {
            if (i + 1 >= argc) die(std::string(what) + " needs a value");
            return argv[++i];
        };
        if (arg == "--spot") spot = to_double(next("--spot"), "--spot");
        else if (arg == "--rate") rate = to_double(next("--rate"), "--rate");
        else if (arg == "--vol") vol = to_double(next("--vol"), "--vol");
        else if (arg == "--moneyness") moneyness = parse_axis(next("--moneyness"), "--moneyness");
        else if (arg == "--maturity") maturity = parse_axis(next("--maturity"), "--maturity");
        else if (arg == "--out") out_path = next("--out");
        else if (arg == "--cp") {
            const std::string_view value = next("--cp");
            if (value == "call") cp = 1;
            else if (value == "put") cp = -1;
            else die("--cp must be call or put");
        } else {
            die("unknown argument '" + std::string(arg) + "'");
        }
    }

    if (out_path.empty()) die("--out is required");
    if (vol <= 0.0) die("--vol must be positive");

    const std::size_t count =
        static_cast<std::size_t>(moneyness.steps) * static_cast<std::size_t>(maturity.steps);

    // Flat arrays and an index range, which is the shape stdpar wants. Structure
    // of arrays rather than array of structs so each output is contiguous.
    std::vector<double> k_out(count), t_out(count);
    std::vector<double> price(count), delta(count), gamma(count);
    std::vector<double> vega(count), theta(count), vanna(count), volga(count);
    std::vector<std::size_t> index(count);
    std::iota(index.begin(), index.end(), std::size_t{0});

    // Raw pointers, not the vectors, so the lambda captures something trivially
    // copyable and usable on a device.
    double* pk = k_out.data();
    double* pt = t_out.data();
    double* ppr = price.data();
    double* pd = delta.data();
    double* pg = gamma.data();
    double* pv = vega.data();
    double* pth = theta.data();
    double* pvn = vanna.data();
    double* pvg = volga.data();
    const int n_t = maturity.steps;
    const Axis mn = moneyness, mt = maturity;

    const auto started = std::chrono::steady_clock::now();

    std::for_each(std::execution::par_unseq, index.begin(), index.end(),
                  [=](std::size_t i) {
                      const int im = static_cast<int>(i / static_cast<std::size_t>(n_t));
                      const int it = static_cast<int>(i % static_cast<std::size_t>(n_t));
                      const double k = mn.at(im) * spot;  // moneyness K/S0 -> strike
                      const double t = mt.at(it);

                      pk[i] = k;
                      pt[i] = t;
                      ppr[i] = black_scholes(spot, k, rate, t, vol, cp, PREM);
                      pd[i] = black_scholes(spot, k, rate, t, vol, cp, DELTA);
                      pg[i] = black_scholes(spot, k, rate, t, vol, cp, GAMMA);
                      pv[i] = black_scholes(spot, k, rate, t, vol, cp, VEGA);
                      pth[i] = black_scholes(spot, k, rate, t, vol, cp, THETA);
                      pvn[i] = black_scholes(spot, k, rate, t, vol, cp, VANNA);
                      pvg[i] = black_scholes(spot, k, rate, t, vol, cp, VOLGA);
                  });

    const auto elapsed = std::chrono::duration<double, std::milli>(
                             std::chrono::steady_clock::now() - started)
                             .count();

    std::FILE* out = std::fopen(out_path.c_str(), "w");
    if (out == nullptr) die("could not open '" + out_path + "' for writing");

    std::fprintf(out, "moneyness,strike,maturity,vol,price,delta,gamma,vega,theta,vanna,volga\n");
    for (std::size_t i = 0; i < count; ++i) {
        std::fprintf(out, "%.6f,%.6f,%.6f,%.6f,%.8f,%.8f,%.10f,%.8f,%.8f,%.8f,%.8f\n",
                     k_out[i] / spot, k_out[i], t_out[i], vol,
                     price[i], delta[i], gamma[i], vega[i], theta[i], vanna[i], volga[i]);
    }
    if (std::fclose(out) != 0) die("failed to close '" + out_path + "'");

    // Machine-readable summary on stdout, so the calling task can record the
    // grid size and the compute time without re-reading the CSV.
    std::printf("points=%zu moneyness=%d maturity=%d vol=%.4f cp=%d msec=%.3f out=%s\n",
                count, moneyness.steps, maturity.steps, vol, cp, elapsed, out_path.c_str());
    return 0;
}
