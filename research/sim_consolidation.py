#!/usr/bin/env python3
"""
固定化カスケードモデルの最小シミュレーション（2026-11-16）

consolidation-cascade-model.md の式をそのまま実装したもの。
1つのシナプス後細胞に3つの入力経路 A / B / C が入る構成
（Frey & Morris のタグ＆捕捉実験の配置）。
- 細胞側カスケード（Ca -> Cyc* -> cAMP -> PKA* -> CREB 3段 -> mRNA -> Protein）は細胞ごと
- D（速い抑圧）/ T（タグ）/ S（固定化）は経路（シナプス）ごと
- sigma は全経路 -1（慣れ型の固定化）

ケース（経路の名前 A／B／C とは別）:
  i: 単発の刺激と回復（短期の慣れだけなら元に戻るか）
  ii: 間隔をあけた強い訓練 x10（固定化するか）
  iii: 弱い訓練（A経路）→ 1時間後に強い訓練（B経路）→ A が便乗するか。C経路は対照
  iv: ii と同じだがタンパク質合成を止める（Protein 生成 = 0）
"""
import numpy as np
from scipy.integrate import solve_ivp
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import time

# ---------------- パラメータ ----------------
P = dict(
    a=5.0, d0=10.0,          # Ca: 駆動と漏れ（tau = 0.1 s）
    k1=1.0, d1=0.5,          # cyclase*
    k2=0.2, d2=0.05,         # cAMP（d2 が dunce 側、k2 が rutabaga 側）
    k3=0.05, d3=0.01, Kh=3.0, nh=3.0,   # PKA*（h は協同性 Hill）
    k4=0.004, k5=0.004, k6=0.004,       # CREB リン酸化 3段
    d4=0.001, d5=0.001, d6=0.001,       # CREB 脱リン酸化（tau 約17分）
    w1=0.001, w2=0.005, w3=0.025, d7=0.0003,   # mRNA（重み 1:5:25、tau 約56分）
    k7=0.003, d8=0.0003,     # Protein（tau 約56分）
    U=0.01, tauD=40.0,       # D: スパイク毎の抑圧と回復
    kT=0.05, tauT=5400.0,    # T: 立ち上がりと寿命（1.5時間）
    k8=2.0e-5, d9=4.0e-6,    # S: 捕捉の速さと忘却（tau 約3日）
    sigma=-1.0,              # 慣れ型
)

# 状態ベクトルの並び
# [Ca, Cyc, cAMP, PKA, C1, C2, C3, mRNA, Prot, DA, TA, SA, DB, TB, SB, DC, TC, SC]
IDX = dict(Ca=0, Cyc=1, cAMP=2, PKA=3, C1=4, C2=5, C3=6, mRNA=7, Prot=8)
PATHS = ["A", "B", "C"]
for i, pth in enumerate(PATHS):
    IDX["D" + pth] = 9 + 3 * i
    IDX["T" + pth] = 10 + 3 * i
    IDX["S" + pth] = 11 + 3 * i


def rhs(t, y, rates, protein_on=True):
    p = P
    Ca, Cyc, cAMP, PKA = y[0], y[1], y[2], y[3]
    C1, C2, C3 = y[4], y[5], y[6]
    mRNA, Prot = y[7], y[8]
    D = {pth: y[IDX["D" + pth]] for pth in PATHS}
    T = {pth: y[IDX["T" + pth]] for pth in PATHS}
    S = {pth: y[IDX["S" + pth]] for pth in PATHS}

    # 細胞の Ca は実効入力の総和で駆動
    I = sum(rates[pth] * D[pth] * (1.0 + S[pth]) for pth in PATHS)
    dCa = p["a"] * I - p["d0"] * Ca
    dCyc = p["k1"] * Ca * (1.0 - Cyc) - p["d1"] * Cyc
    dcAMP = p["k2"] * Cyc - p["d2"] * cAMP
    h = cAMP ** p["nh"] / (p["Kh"] ** p["nh"] + cAMP ** p["nh"])
    dPKA = p["k3"] * h * (1.0 - PKA) - p["d3"] * PKA

    C0 = max(0.0, 1.0 - C1 - C2 - C3)
    dC1 = p["k4"] * PKA * C0 - p["k5"] * PKA * C1 - p["d4"] * C1
    dC2 = p["k5"] * PKA * C1 - p["k6"] * PKA * C2 - p["d5"] * C2
    dC3 = p["k6"] * PKA * C2 - p["d6"] * C3

    dmRNA = p["w1"] * C1 + p["w2"] * C2 + p["w3"] * C3 - p["d7"] * mRNA
    dProt = (p["k7"] * mRNA if protein_on else 0.0) - p["d8"] * Prot

    dy = np.zeros_like(y)
    dy[0:9] = [dCa, dCyc, dcAMP, dPKA, dC1, dC2, dC3, dmRNA, dProt]
    for pth in PATHS:
        r = rates[pth]
        dD = (1.0 - D[pth]) / p["tauD"] - p["U"] * r * D[pth]
        A = 1.0 if r >= 2.0 else 0.0
        dT = p["kT"] * A * (1.0 - T[pth]) - T[pth] / p["tauT"]
        sat = (1.0 + S[pth]) if p["sigma"] < 0 else 1.0  # 弱化側の床 S=-1
        dS = p["k8"] * p["sigma"] * T[pth] * Prot * sat - p["d9"] * S[pth]
        dy[IDX["D" + pth]] = dD
        dy[IDX["T" + pth]] = dT
        dy[IDX["S" + pth]] = dS
    return dy


def run(schedule, protein_on=True):
    """schedule: [(t_end, {path: rate}), ...] 開始は t=0、区間ごとに定数レート"""
    y = np.zeros(18)
    for pth in PATHS:
        y[IDX["D" + pth]] = 1.0
    t0 = 0.0
    ts, ys = [0.0], [y.copy()]
    for t_end, rates in schedule:
        dur = t_end - t0
        n = max(2, int(dur / 2.0) + 1) if dur <= 600 else max(2, int(dur / 20.0) + 1)
        sol = solve_ivp(rhs, (t0, t_end), y, method="LSODA",
                        args=(rates, protein_on),
                        t_eval=np.linspace(t0, t_end, n), rtol=1e-7, atol=1e-9)
        ts.extend(sol.t[1:])
        ys.extend(sol.y.T[1:])
        y = sol.y[:, -1]
        t0 = t_end
    return np.array(ts), np.array(ys)


def bouts(path, rate, start0, n_bouts, on=30.0, period=300.0):
    """反復バウトをスケジュール区間のリストに展開"""
    segs = []
    t = start0
    for _ in range(n_bouts):
        segs.append((t + on, {path: rate}))
        segs.append((t + period, {}))
        t += period
    return segs


def clean(segs):
    """空区間を除き、レート辞書に無い経路を 0 で埋める"""
    out = []
    last = 0.0
    for t_end, rates in segs:
        if t_end <= last:
            continue
        full = {pth: rates.get(pth, 0.0) for pth in PATHS}
        out.append((t_end, full))
        last = t_end
    return out


def weff(ys, pth):
    return ys[:, IDX["D" + pth]] * (1.0 + ys[:, IDX["S" + pth]])


# ---------------- シナリオ ----------------
t_start = time.time()
results = {}

# A: 5 Hz を 120 秒 → 480 秒観察
schedA = clean([(120.0, {"A": 5.0}), (600.0, {})])
results["A"] = run(schedA)

# B: 20 Hz x 30 秒を 300 秒周期で 10 回 → 3 時間観察
segsB = bouts("A", 20.0, 0.0, 10)
endB = segsB[-1][0]
schedB = clean(segsB + [(endB + 10800.0, {})])
results["B"] = run(schedB)

# C: A に弱く 3 Hz x 15 秒 → 1 時間後に B を強く 5 バウト → 2 時間観察
# （2026-11-17 修正：弱い刺激を 60 秒 → 15 秒に短縮。60 秒版では弱い刺激
#  alone でもタンパク質ピーク 1.09 ができ自己捕捉 S_A = -0.057 が混入した。
#  15 秒版はタンパク質ピーク 0.11、自己捕捉 -0.003 で、便乗分 -0.051 だけが残る。
#  他のパラメータには触らない。タグは 1 時間後に T_A = 0.27 残る。）
segsC = [(15.0, {"A": 3.0}), (3600.0, {})] + bouts("B", 20.0, 3600.0, 5)
endC = segsC[-1][0]
schedC = clean(segsC + [(endC + 7200.0, {})])
results["C"] = run(schedC)

# C0: C と同じ弱い刺激だけ（B なし）の対照。同じ終了時刻まで休止させる。
schedC0 = clean([(15.0, {"A": 3.0}), (endC + 7200.0, {})])
results["C0"] = run(schedC0)

# D: B と同じだがタンパク質合成なし
results["D"] = run(schedB, protein_on=False)

elapsed = time.time() - t_start

# ---------------- 結果の要約 ----------------
tA, yA = results["A"]
tB, yB = results["B"]
tC, yC = results["C"]
tC0, yC0 = results["C0"]
tD, yD = results["D"]
print(f"計算時間: {elapsed:.2f} 秒（CPUのみ）")
print(f"Case i: 刺激中の w_eff 最小 = {weff(yA, 'A').min():.3f} / "
      f"終了時 w_eff = {weff(yA, 'A')[-1]:.3f} / S_A = {yA[-1, IDX['SA']]:+.4f}")
print(f"Case ii: Protein ピーク = {yB[:, IDX['Prot']].max():.2f} / "
      f"S_A = {yB[-1, IDX['SA']]:+.3f} / 残る w_eff = {1.0 + yB[-1, IDX['SA']]:.3f}")
print(f"Case iii: S_A（弱→便乗） = {yC[-1, IDX['SA']]:+.3f} / S_B（強） = {yC[-1, IDX['SB']]:+.3f} / "
      f"S_C（対照） = {yC[-1, IDX['SC']]:+.4f}")
print(f"Case iii 対照: 弱い刺激だけの自己捕捉 S_A = {yC0[-1, IDX['SA']]:+.4f} / "
      f"純粋な便乗分 = {yC[-1, IDX['SA']] - yC0[-1, IDX['SA']]:+.3f} / "
      f"弱い刺激だけの Protein ピーク = {yC0[:, IDX['Prot']].max():.2f}")
print(f"Case iv: タンパク質なし S_A = {yD[-1, IDX['SA']]:+.4f}（Case ii と動きは同一のはず）")

# ---------------- 図 ----------------
# 構成：各ケースとも、上段に「入力」（刺激スケジュール）の帯、下段に
# 中間値（破線）と出力（実線）を置く。入力は従来タイトル文でしか
# 示されていなかったため、同じ時間軸の帯として描くことにした。
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = "Noto Sans CJK JP"

RMAX = 20.0  # 入力帯の高さの基準 [Hz]

def draw_input(ax, sched, div):
    """入力帯：A 経路（上段・濃灰）と B 経路（下段・薄灰）。
    帯の高さは刺激レートに比例（RMAX で満杯）。"""
    bands = {"A": (1.0, "#666666"), "B": (0.0, "#AAAAAA")}
    prev = 0.0
    for t_end, rates in sched:
        for pth, (y0, color) in bands.items():
            r = rates.get(pth, 0.0)
            if r > 0:
                ax.fill_between([prev / div, t_end / div],
                                y0, y0 + 0.9 * r / RMAX, color=color)
        prev = t_end
    ax.set_ylim(0, 2)
    ax.set_yticks([0.45, 1.45])
    ax.set_yticklabels(["入力B", "入力A"], fontsize=8)
    ax.tick_params(axis="x", labelbottom=False)
    ax.grid(alpha=0.3)

fig = plt.figure(figsize=(11, 8.5))
gs = fig.add_gridspec(4, 2, height_ratios=[1, 5, 1, 5], hspace=0.55,
                      wspace=0.22, top=0.93, bottom=0.09, left=0.09, right=0.98)

# --- ケース i ---
axin = fig.add_subplot(gs[0, 0])
ax = fig.add_subplot(gs[1, 0], sharex=axin)
draw_input(axin, schedA, 1.0)
ax.plot(tA, weff(yA, "A"), label=r"$w_{\mathrm{eff},A}$")
ax.plot(tA, yA[:, IDX["DA"]], "--", alpha=0.6, label=r"$D_A$")
ax.set_xlabel("時間 [秒]"); ax.set_title("ケースi：単発の刺激と回復", fontsize=11)
ax.legend(); ax.grid(alpha=0.3)

# --- ケース ii ---
axin = fig.add_subplot(gs[0, 1])
ax = fig.add_subplot(gs[1, 1], sharex=axin)
draw_input(axin, schedB, 3600.0)
ax.plot(tB / 3600, weff(yB, "A"), label=r"$w_{\mathrm{eff},A}$")
ax.plot(tB / 3600, 1.0 + yB[:, IDX["SA"]], label=r"$1 + S_A$")
ax.plot(tB / 3600, yB[:, IDX["Prot"]] / max(1e-9, yB[:, IDX["Prot"]].max()),
        "--", alpha=0.6, label="Protein（中間値・規格化）")
ax.set_xlabel("時間 [時間]"); ax.set_title("ケースii：間隔を空けた強い訓練 ×10", fontsize=11)
ax.legend(); ax.grid(alpha=0.3)

# --- ケース iii ---
axin = fig.add_subplot(gs[2, 0])
ax = fig.add_subplot(gs[3, 0], sharex=axin)
draw_input(axin, schedC, 3600.0)
axin.annotate("A は 3 Hz × 15秒", xy=(0.015, 1.5), xycoords=("axes fraction", "data"),
              fontsize=8)
ax.plot(tC / 3600, yC[:, IDX["SA"]], label=r"$S_A$")
ax.plot(tC / 3600, yC[:, IDX["SB"]], label=r"$S_B$")
ax.plot(tC / 3600, yC[:, IDX["SC"]], label=r"$S_C$")
ax.set_xlabel("時間 [時間]")
ax.set_title("ケースiii：弱い刺激 A、1時間後に強い刺激 B（タグ捕捉）", fontsize=11)
ax.legend(); ax.grid(alpha=0.3)

# --- ケース iv（入力はケース ii と同じ。タンパク質合成だけを止める） ---
axin = fig.add_subplot(gs[2, 1])
ax = fig.add_subplot(gs[3, 1], sharex=axin)
draw_input(axin, schedB, 3600.0)
ax.plot(tB / 3600, 1.0 + yB[:, IDX["SA"]], label=r"ケースii：$1 + S_A$")
ax.plot(tD / 3600, 1.0 + yD[:, IDX["SA"]], label=r"ケースiv：$1 + S_A$")
ax.set_xlabel("時間 [時間]")
ax.set_title("ケースiv：タンパク質合成を止める（ケースii との比較）", fontsize=11)
ax.legend(); ax.grid(alpha=0.3)

fig.suptitle("上の帯＝入力（刺激）、破線＝中間値、実線＝出力", fontsize=11)
fig.savefig("/home/hatch/workspace/next-project-in-silico/sim_consolidation.png", dpi=110)
print("図を保存: sim_consolidation.png")
