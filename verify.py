"""Cross-check the published estimates from the supplied Parquet files."""
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from time_pressure_moves import extract_moves, select_games

raw = pd.read_parquet("data/raw_games.parquet")
assert raw.Site.is_unique and len(raw) == 144000
initial, inc = raw.TimeControl.str.extract(r"^(\d+)\+(\d+)$").astype(float).values.T
games = raw.loc[
    (initial + 40*inc >= 30) & (initial + 40*inc < 1500)
    & raw.Result.isin(["1-0", "0-1", "1/2-1/2"])
    & ~raw.WhiteTitle.eq("BOT") & ~raw.BlackTitle.eq("BOT")
    & raw.Termination.eq("Normal")
]
assert len(games) == 94244
gap = games.WhiteElo.astype(float) - games.BlackElo
favorite = np.sign(gap) * games.Result.map({"1-0": 1, "0-1": -1, "1/2-1/2": 0})
tail = favorite[gap.abs() > 400]
observed = (tail.mean()+1)/2
expected = (1/(1+np.exp(-np.log(10)*gap.abs()[tail.index]/400))).mean()
print(len(games), len(tail), tail.value_counts().to_dict(), observed, expected, flush=True)
assert len(tail) == 1810
np.testing.assert_allclose([observed, expected], [0.86850829, 0.95713990])

frame = pd.read_parquet("data/time_pressure_game_frame.parquet")
assert frame.Site.isin(raw.Site).all()
eligible, _ = select_games(frame)
moves, _, _ = extract_moves(eligible, pd.read_parquet("data/time_pressure_annotations.parquet"))
df = moves.loc[~moves.post_mate].copy()
df["loss"] = (df.post_cp <= df.pre_cp-200).astype(int)
assert (len(df), df.game_id.nunique(), df.loss.sum()) == (138396, 3809, 9618)
# Refit by maximum likelihood using a separate logit implementation and raw units.
df["band"] = np.searchsorted([5, 15, 30, 60], df.pre_clock)
fit = smf.logit(
    "loss ~ C(band, Treatment(2)) + rating + C(phase) + C(speed) + "
    "np.log(initial_seconds) + increment_seconds + pre_cp + np.abs(pre_cp) + "
    "legal_moves + C(color) + C(month)", data=df
).fit(disp=False, cov_type="cluster", cov_kwds={"groups": df.game_id})
key = "C(band, Treatment(2))[T.0]"
estimate = np.exp([fit.params[key], *fit.conf_int().loc[key]])
print("Adjusted OR and game-clustered interval", estimate)
np.testing.assert_allclose(estimate, [1.43538, 1.12968, 1.82380], atol=1e-5)

