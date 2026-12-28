"""Generate a reproducible synthetic benchmark from legal positions and Gambit prompts.

Run in the Gambit backend container. No user games or account data are read.
"""
import json
import os
from types import SimpleNamespace

import chess
import chess.engine

from ml.coaching import board_tactics, coach_chain, evidence, prompts

GAMES = [
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3 Nb8 d4 Nbd7",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 f3 Be7 Qd2 O-O",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 h6 Bh4 b6 cxd5 exd5",
    "Nf3 d5 g3 Nf6 Bg2 e6 O-O Be7 d3 O-O Nbd2 c5 e4 Nc6 Re1 dxe4 dxe4",
]


def pv_data(engine, board):
    lines = []
    for info in engine.analyse(board, chess.engine.Limit(depth=8), multipv=3):
        score = info["score"].white()
        lines.append({"uci": [m.uci() for m in info.get("pv", [])[:6]],
                      "cp": score.score(), "mate": score.mate()})
    return lines


def score(lines):
    return {"cp": lines[0]["cp"], "mate": lines[0]["mate"]}


def main():
    samples = []
    with chess.engine.SimpleEngine.popen_uci(os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")) as engine:
        for game in GAMES:
            board = chess.Board()
            for ply, san in enumerate(game.split()):
                move = board.parse_san(san)
                if ply in (3, 6, 9, 12, 15, 17):
                    before = board.copy()
                    after = board.copy()
                    after.push(move)
                    lines, replies = pv_data(engine, before), pv_data(engine, after)
                    obj = SimpleNamespace(fen_before=before.fen(), fen_after=after.fen(), uci=move.uci(),
                        san=san, colour=chess.COLOR_NAMES[before.turn], move_number=before.fullmove_number,
                        label="Inaccuracy", forced=False, cp_loss=80, lines=lines, after_lines=replies,
                        before_score=score(lines), after_score=score(replies))
                    facts = evidence.position_evidence(obj, rich=True)
                    facts["learner_colour"] = "white"
                    samples.append((before, after, move, lines, replies, facts))
                board.push(move)
    rows = []
    def add(name, messages):
        rows.append({"id": f"{name}-{len(rows):02d}", "task": name, "messages": messages})

    for before, after, move, lines, replies, facts in samples[:10]:
        add("review", coach_chain.inference_messages("review", prompts.review_data(facts)))
    for before, after, move, lines, replies, facts in samples[6:16]:
        def coloured(start, pv):
            return evidence.coloured_line(start.fen(), pv["uci"], limit=6)
        data = {"position_before": prompts.board_snapshot(before.fen()),
                "position_after": prompts.board_snapshot(after.fen()),
                "played": {"colour": chess.COLOR_NAMES[before.turn], "san": before.san(move)},
                "learner_colour": "white", "move_delta": board_tactics.move_delta(before, move, include_replies=False),
                "alternatives_to_played_move": [coloured(before, x) for x in lines],
                "responses_after_played_move": [coloured(after, x) for x in replies]}
        add("exploration", coach_chain.inference_messages("exploration", data))
    for before, after, move, lines, replies, facts in samples[:6]:
        add("hint", coach_chain.inference_messages("hint", {"position": before.fen(),
            "learner_colour": chess.COLOR_NAMES[before.turn], "attempt": before.san(move),
            "conceptual_hints": ["Check whether the moved piece leaves a target undefended."]}))
    for before, after, move, lines, replies, facts in samples[8:14]:
        best = chess.Move.from_uci(lines[0]["uci"][0])
        reply = chess.Move.from_uci(replies[0]["uci"][0])
        add("opening", coach_chain.inference_messages("opening", {"position": before.fen(),
            "played": before.san(move), "alternative": before.san(best),
            "reply_to_played": after.san(reply), "opening_plan": "Develop pieces and contest the centre.",
            "move_delta": board_tactics.move_delta(before, move, include_replies=False)}))
    for before, after, move, lines, replies, facts in samples[12:18]:
        add("human", coach_chain.inference_messages("human", {"position": prompts.board_snapshot(before.fen()),
            "played": before.san(move), "lines": [{"perspective": f"rating {rating}",
                "events": board_tactics.line_events(before.fen(), pv["uci"])}
                for rating, pv in zip((2600, 1300), lines)]}))
    for before, after, move, lines, replies, facts in samples[16:22]:
        add("lesson", coach_chain.inference_messages("lesson", {"chapters": [
            {"title": "Recognise the position", "paragraphs": ["Identify the central pawn structure and development."],
             "positions": [{"fen": before.fen()}]},
            {"title": "Compare plans", "paragraphs": ["Compare the immediate exchange with developing a piece."],
             "positions": [{"fen": after.fen()}]}], "stockfish_checks": [], "stockfish_warnings": []}))
    for before, after, move, lines, replies, facts in samples[:6]:
        reply = chess.Move.from_uci(replies[0]["uci"][0])
        add("format", coach_chain.format_messages("review", [
            {"inference": f"{chess.COLOR_NAMES[before.turn].title()} played {before.san(move)}."},
            {"inference": f"{chess.COLOR_NAMES[after.turn].title()} can reply with {after.san(reply)}."}]))
    assert len(rows) == 50
    with open(os.getenv("CORPUS_PATH", "/tmp/gambit-corpus.jsonl"), "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
