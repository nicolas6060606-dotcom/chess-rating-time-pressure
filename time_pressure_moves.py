"""Convert archived PGN annotations into auditable move-level observations."""

from collections import Counter
from io import StringIO

import chess
import chess.pgn
import pandas as pd


SPEEDS = ["Bullet", "Blitz", "Rapid"]
RATING_TIERS = ["Below 1400", "1400 to <1800", "1800 and above"]
TIME_BANDS = ["0-5 s", ">5-15 s", ">15-30 s", ">30-60 s", ">60 s"]
CLOCK_TOLERANCE = 1  # The archive rounds the underlying clock to whole seconds.
MAX_CP = 10_000
COMPETITIVE_CP = 300


def select_games(frame):
    """Keep ordinary rated games with a valid clock and game header."""
    frame = frame.copy()
    date = pd.to_datetime(frame["UTCDate"], errors="coerce")
    frame["month"] = date.dt.strftime("%Y-%m")
    frame["game_id"] = frame["Site"].str.extract(r"^https://lichess\.org/([a-zA-Z0-9]{8})$")
    clock = frame["TimeControl"].str.extract(r"^(\d+)\+(\d+)$").astype(float)
    frame["initial_seconds"], frame["increment_seconds"] = clock[0], clock[1]
    estimated = frame["initial_seconds"] + 40 * frame["increment_seconds"]
    frame["speed"] = pd.cut(estimated, [30, 180, 480, 1500], labels=SPEEDS, right=False)
    event_speed = frame["Event"].str.extract(r"^Rated (Bullet|Blitz|Rapid) game$", expand=False)
    ratings = frame[["WhiteElo", "BlackElo"]]
    rules = [
        ("Invalid ID, date or time", frame["game_id"].notna() & frame["UTCTime"].notna()
         & frame["month"].eq(frame["source_shard"].str[:7])),
        ("Outside ordinary rated Bullet, Blitz or Rapid", event_speed.notna()),
        ("Invalid clock or event/clock mismatch", frame["speed"].eq(event_speed)
         & frame["initial_seconds"].gt(0)),
        ("Missing or out-of-range rating", ratings.ge(400).all(axis=1) & ratings.le(4000).all(axis=1)),
        ("BOT title on either side", ~(frame["WhiteTitle"].eq("BOT") | frame["BlackTitle"].eq("BOT"))),
        ("Invalid or unresolved result", frame["Result"].isin(["1-0", "1/2-1/2", "0-1"])),
        ("Other termination", frame["Termination"].isin(["Normal", "Time forfeit"])),
    ]
    keep = pd.Series(True, index=frame.index)
    audit = [("Candidate games", 0, len(frame))]
    for label, passed in rules:
        rejected = int((keep & ~passed).sum())
        keep &= passed
        audit.append((label, rejected, int(keep.sum())))
    eligible = frame.loc[keep].drop_duplicates("game_id").copy()
    audit.append(("Duplicate ID after eligibility checks", int(keep.sum()) - len(eligible), len(eligible)))
    eligible["annotation_available"] = eligible["has_clock_tag"] & eligible["has_eval_tag"]
    annotated_count = int(eligible["annotation_available"].sum())
    audit.append(("Missing clock or engine tags", len(eligible) - annotated_count, annotated_count))
    return eligible, pd.DataFrame(audit, columns=["step", "excluded", "remaining"])


def parse_game(record, audit, game_audit):
    """Read one mainline, keeping separate snapshots for the two players."""
    game = chess.pgn.read_game(StringIO(record.movetext))
    if game is None or game.errors or game.headers["Result"] != record.Result:
        game_audit["PGN error or result mismatch"] += 1
        return
    board = game.board()
    if board.fen() != chess.Board().fen():
        game_audit["Nonstandard starting position"] += 1
        return
    game_audit["Parsed games"] += 1

    clocks = {chess.WHITE: None, chess.BLACK: None}
    previous_eval = None
    for ply, node in enumerate(game.mainline(), start=1):
        audit["Parsed mainline plies"] += 1
        mover = board.turn
        fullmove = board.fullmove_number
        pre_clock = clocks[mover]  # Same side at ply t-2, including the increment already earned.
        post_clock = node.clock()
        pre_eval = previous_eval  # The position after the opponent's immediately preceding move.
        post_eval = node.eval()
        clocks[mover], previous_eval = post_clock, post_eval  # Keep None so missing tags break adjacency.

        reason = None
        if ply <= 4:
            reason = "First four plies"
        elif pre_clock is None or post_clock is None:
            reason = "Missing adjacent clock"
        elif (
            min(pre_clock, post_clock) < 0
            or pre_clock > record.initial_seconds + (fullmove - 1) * record.increment_seconds + CLOCK_TOLERANCE
            or post_clock > pre_clock + record.increment_seconds + CLOCK_TOLERANCE
        ):
            reason = "Clock inconsistency"
        elif pre_eval is None or post_eval is None:
            reason = "Missing adjacent eval"
        else:
            before, after = pre_eval.pov(mover), post_eval.pov(mover)
            pre_cp, post_cp = before.score(), after.score()
            if before.is_mate():
                reason = "Pre-move forced mate"
            elif abs(pre_cp) > MAX_CP or (post_cp is not None and abs(post_cp) > MAX_CP):
                reason = "Extreme centipawn value"
            elif abs(pre_cp) > COMPETITIVE_CP:
                reason = "Pre-move eval outside +/-300 cp"

        if reason:
            audit[reason] += 1
        else:
            audit["Post-move mate (sensitivity only)" if after.is_mate() else "Primary moves"] += 1
            yield {
                "game_id": record.game_id, "source_shard": record.source_shard, "month": record.month,
                "speed": record.speed, "termination": record.Termination,
                "initial_seconds": record.initial_seconds, "increment_seconds": record.increment_seconds,
                "color": "White" if mover else "Black", "ply": ply, "fullmove": fullmove,
                "rating": record.WhiteElo if mover else record.BlackElo,
                "pre_clock": pre_clock, "post_clock": post_clock,
                "pre_cp": pre_cp, "post_cp": post_cp,
                "cp_loss": None if after.is_mate() else pre_cp - post_cp,
                "post_mate": after.is_mate(),
                "post_mate_against_mover": after.is_mate() and after < chess.engine.Cp(0),
                "legal_moves": board.legal_moves.count(),
            }
        board.push(node.move)


def extract_moves(games, annotations):
    joined = games.loc[games["annotation_available"]].merge(
        annotations, on="Site", how="left", validate="one_to_one",
    )
    assert joined["movetext"].notna().all()
    reasons = ["Parsed mainline plies", "First four plies", "Missing adjacent clock",
               "Clock inconsistency", "Missing adjacent eval", "Pre-move forced mate",
               "Extreme centipawn value", "Pre-move eval outside +/-300 cp",
               "Post-move mate (sensitivity only)", "Primary moves"]
    audit = Counter(dict.fromkeys(reasons, 0))
    game_audit = Counter({"Annotated eligible games": len(joined), "Parsed games": 0,
                          "PGN error or result mismatch": 0, "Nonstandard starting position": 0})
    moves = pd.DataFrame(
        row for game in joined.itertuples(index=False) for row in parse_game(game, audit, game_audit)
    )
    assert audit["Parsed mainline plies"] == sum(audit[key] for key in reasons[1:])
    assert game_audit["Annotated eligible games"] == sum(
        game_audit[key] for key in ["Parsed games", "PGN error or result mismatch", "Nonstandard starting position"]
    )
    assert len(moves) == audit["Primary moves"] + audit["Post-move mate (sensitivity only)"]
    assert not moves.duplicated(["game_id", "ply"]).any()
    moves["time_band"] = pd.cut(moves["pre_clock"], [-1, 5, 15, 30, 60, float("inf")],
                                labels=TIME_BANDS)
    moves["tier"] = pd.cut(moves["rating"], [0, 1400, 1800, float("inf")],
                           labels=RATING_TIERS, right=False)
    moves["phase"] = pd.cut(moves["fullmove"], [2, 15, 30, float("inf")],
                            labels=["Moves 3-15", "Moves 16-30", "Moves 31+"])
    moves["major"] = moves["cp_loss"].ge(200).astype(int)
    moves["major_with_mate"] = (moves["major"].eq(1) | moves["post_mate_against_mover"]).astype(int)
    assert moves[["time_band", "tier", "phase"]].notna().all().all()
    game_audit["Games with at least one primary move"] = moves.loc[~moves["post_mate"], "game_id"].nunique()
    return (
        moves,
        pd.DataFrame(audit.items(), columns=["step", "plies"]),
        pd.DataFrame(game_audit.items(), columns=["step", "games"]),
    )
