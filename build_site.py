"""Prepare browser data from the same published tables and an illustrative move."""
import io
import json
from pathlib import Path

import chess.pgn
import pandas as pd
from time_pressure_moves import select_games, extract_moves

games, _ = select_games(pd.read_parquet("data/time_pressure_game_frame.parquet"))
tags = pd.read_parquet("data/time_pressure_annotations.parquet")
# First qualifying example in archive order, chosen to show the event definition.
for i in games.index[games.annotation_available]:
    one = games.loc[[i]]
    moves, _, _ = extract_moves(one, tags)
    examples = moves.query("major == 1 and 0 < pre_clock <= 5 and color == 'White'")
    if not examples.empty:
        break
row = examples.iloc[0]
game = chess.pgn.read_game(io.StringIO(tags.set_index("Site").loc[one.Site.iloc[0], "movetext"]))
node = list(game.mainline())[int(row.ply)-1]
example = dict(url=one.Site.iloc[0], turn=int(row.fullmove), san=node.san(),
               clock=int(row.pre_clock), before=int(row.pre_cp), after=int(row.post_cp),
               squares=[node.move.from_square, node.move.to_square],
               boards=[[board.piece_at(j).unicode_symbol() if board.piece_at(j) else ""
                        for j in range(64)] for board in [node.parent.board(), node.board()]])
print({k:v for k,v in example.items() if k!="boards"})
def records(name):
    return pd.read_csv("results/"+name+".csv").to_dict("records")

payload = dict(example=example, gaps=records("gap_calibration"),
               clock=records("time_pressure/rates_by_time") + records("time_pressure/rates_by_time_and_rating"))
Path("study.js").write_text("const study = "+json.dumps(payload, allow_nan=False)+";\n", encoding="utf8")
