import json, chess
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import engine
from app.models import GameAnalysis,AnalyzedMove
from app.puzzle_models import Puzzle
from ml.coaching import evidence,prompts,exploration
from ml.curriculum.study import chapters
from ml.openings.course import BY_ID as openings
from ml.endgames.course import BY_ID as endings
from ml.learning.catalog import BY_ID as concepts
suite=[]
def add(kind,msg,budget,maximum): suite.append(dict(kind=kind,messages=msg,budget=budget,maximum=maximum))
with Session(engine()) as db:
 run=db.scalar(select(GameAnalysis).where(GameAnalysis.status=="complete").order_by(GameAnalysis.finished_at.desc()))
 moves=[m for m in db.scalars(select(AnalyzedMove).where(AnalyzedMove.analysis_id==run.id).order_by(AnalyzedMove.ply)) if m.label.lower() in ("blunder","mistake","inaccuracy","miss","good","great","brilliant","tricky") and not m.forced]
 chosen=moves[::max(1,len(moves)//4)][:4]
 if len(chosen)<4: raise RuntimeError("Not enough saved review positions")
 for m in chosen:
  facts=evidence.position_evidence(m,None,rich=True)
  q="Return a JSON object with exactly two string fields: wrong (why the played move is worse and how the opponent can respond) and better (what the top move achieves and why it matters). No markdown. Refer only to supplied legal lines."
  add("analysis",prompts.messages(facts,[],q),1024,2048)
 for m in chosen:
  board=chess.Board(m.fen_before); played=chess.Move.from_uci(m.uci)
  data={"fen_before":m.fen_before,"fen":m.fen_after,"san":m.san,"description":exploration.move_description(board,played),"before_lines":[{"uci":l["uci"],"san":l["san"]} for l in m.lines[:3]],"lines":[{"uci":l["uci"],"san":l["san"]} for l in (m.after_lines or [])[:3]]}
  add("exploration",exploration.comment_inputs(data)[0],512,1024)
 puzzles=list(db.scalars(select(Puzzle).where(Puzzle.active.is_(True)).order_by(Puzzle.rating,Puzzle.id)))
 for p in [puzzles[int((len(puzzles)-1)*x)] for x in (0,.33,.66,1)]:
  b=chess.Board(p.fen); san=[]
  for u in p.solution[:8]:
   m=chess.Move.from_uci(u)
   if m not in b.legal_moves: break
   san.append({"colour":chess.COLOR_NAMES[b.turn],"san":b.san(m)});b.push(m)
  msg=[{"role":"system","content":"You are a practical chess puzzle coach. Explain the concrete tactical idea, why the sequence works and the opponent's response. Use only the supplied legal line. Avoid numerical evaluations and generic advice. Use up to three short sentences."},{"role":"user","content":json.dumps({"fen":p.fen,"theme":p.themes,"solution":san})}]
  add("puzzle",msg,512,1024)
 for m in chosen:
  lines=m.lines[:3]; board=chess.Board(m.fen_before)
  entries=[{"step":i,"perspective":"Human-style candidate","line":evidence.coloured_line(m.fen_before,l["uci"][:4])} for i,l in enumerate(lines)]
  msg=[{"role":"system","content":"Explain each supplied chess line in one or two short sentences. Use concrete ideas supported by the moves. These are candidate human-style lines, not forced moves. Do not mention centipawns. Return only a JSON object mapping each step number to its explanation."},{"role":"user","content":json.dumps({"played":m.san,"lines":entries})}]
  add("maia",msg,512,1024)
 for kind,ids in [("opening",list(openings)[:2]),("endgame",list(endings)[:1]),("concept",list(concepts)[:1])]:
  for lesson in ids:
   material=chapters(kind,lesson)
   msg=[{"role":"system","content":"You are a chess teacher. Expand each supplied chapter with one useful conceptual paragraph. Explain a causal connection between the position and plan, and give a concrete way to test it. Each paragraph should be distinct, around 45 to 75 words. Do not invent moves, variations, historical claims, evaluations or links. Do not use algebraic move notation. Return only JSON in the form {\"notes\":[\"paragraph for chapter 1\"]}, one entry per chapter."},{"role":"user","content":json.dumps({"chapters":[{k:c[k] for k in ("title","paragraphs","question","answer")} for c in material]})}]
   add("lesson",msg,1024,3072)
assert len(suite)==20, len(suite)
open("/tmp/gambit-bench-suite.json","w").write(json.dumps(suite))
print("suite ready",len(suite),flush=True)
