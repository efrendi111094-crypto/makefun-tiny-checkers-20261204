import json, os, sys, urllib.request, urllib.error

ENV = os.environ["MAKEFUN_ENV_URL"]
MATE = 100000
INF = 10 ** 9
F = "abcdefgh"

# ---- tunable knobs (self-play A/B; baked defaults = final v3) ----
CFG = {"KING": 220, "MOB": 4, "BACK": 6, "END": 1.0, "ADV": 1.0}

# ---- geometry: 32 dark squares, s = rank*4 + (file - rank%2)//2 ----
NB = []
for _s in range(32):
    _r, _f = _s // 4, (_s % 4) * 2 + (_s // 4) % 2
    _row = []
    for _dr, _df in ((1, -1), (1, 1), (-1, -1), (-1, 1)):
        def _t(_r2, _f2):
            if 0 <= _r2 < 8 and 0 <= _f2 < 8 and (_r2 + _f2) % 2 == 0:
                return _r2 * 4 + (_f2 - (_r2 % 2)) // 2
            return -1
        _row.append((_t(_r + _dr, _f + _df), _t(_r + 2 * _dr, _f + 2 * _df)))
    NB.append(tuple(_row))
NB = tuple(NB)
FWD = ((0, 1), (2, 3))
TOP = (7, 0)
EVEN = 0x0F0F0F0F
ODD = 0xF0F0F0F0
NL = 0x01010101
NR = 0x80808080
MAN = 100


def build_tables():
    k = CFG["KING"]
    adv = CFG["ADV"]
    back = CFG["BACK"]
    # man advancement by rank: quadratic ramp, scaled by ADV
    mr = tuple(round((0, 2, 5, 9, 14, 20, 27, 36)[r] * adv) for r in range(8))
    mf = (0, 2, 3, 4, 4, 3, 2, 0)
    kr = (0, 1, 2, 3, 3, 2, 1, 0)
    kf = (0, 1, 2, 3, 3, 2, 1, 0)
    pm = []
    pk = []
    for s in range(32):
        r, f = s // 4, (s % 4) * 2 + (s // 4) % 2
        pm.append(MAN + mr[r] + mf[f] + (back if r == 0 else 0))
        pk.append(k + kr[r] + kf[f])
    return tuple(pm), tuple(pk)


PM, PK = build_tables()


def sqname(s):
    r, f = s // 4, (s % 4) * 2 + (s // 4) % 2
    return F[f] + str(r + 1)


def sqof(name):
    f = ord(name[0]) - 97
    r = ord(name[1]) - 49
    return r * 4 + (f - (r % 2)) // 2


def parse(pos):
    parts = pos.split()
    b = w = k = 0
    for i, ch in enumerate(parts[0]):
        if ch == "b":
            b |= 1 << i
        elif ch == "B":
            b |= 1 << i
            k |= 1 << i
        elif ch == "w":
            w |= 1 << i
        elif ch == "W":
            w |= 1 << i
            k |= 1 << i
    side = 0 if parts[1] == "b" else 1
    return b, w, k, side, int(parts[2])


def apply_mv(b, w, k, side, mv):
    frm, to, caps, crown = mv[0], mv[1], mv[2], mv[3]
    if side == 0:
        b = (b & ~(1 << frm)) | (1 << to)
        w &= ~caps
    else:
        w = (w & ~(1 << frm)) | (1 << to)
        b &= ~caps
    was = (k >> frm) & 1
    k &= ~(1 << frm)
    if was or crown:
        k |= 1 << to
    return b, w, k


def _cap_up(bb, opp, E):
    # captures toward higher ranks: land +7 (left) / +9 (right)
    if bb & ~0x11111111 & (E >> 7) & (((opp >> 3) & EVEN) | ((opp >> 4) & ODD)):
        return True
    if bb & ~0x88888888 & (E >> 9) & (((opp >> 4) & EVEN) | ((opp >> 5) & ODD)):
        return True
    return False


def _cap_dn(bb, opp, E):
    # captures toward lower ranks: land -9 (left) / -7 (right)
    if bb & ~0x11111111 & (E << 9) & (((opp << 5) & EVEN) | ((opp << 4) & ODD)):
        return True
    if bb & ~0x88888888 & (E << 7) & (((opp << 4) & EVEN) | ((opp << 3) & ODD)):
        return True
    return False


def _any_cap(b, w, k, side):
    own = b if side == 0 else w
    opp = w if side == 0 else b
    E = ~(b | w) & 0xFFFFFFFF
    men = own & ~k
    kings = own & k
    if side == 0:
        return _cap_up(men, opp, E) or _cap_up(kings, opp, E) \
            or _cap_dn(kings, opp, E)
    return _cap_dn(men, opp, E) or _cap_dn(kings, opp, E) \
        or _cap_up(kings, opp, E)


def _any_quiet(b, w, k, side):
    own = b if side == 0 else w
    E = ~(b | w) & 0xFFFFFFFF
    men = own & ~k
    kings = own & k
    if side == 0:
        return _fwd(men, E) > 0 or _steps(kings, E) > 0
    return _bwd(men, E) > 0 or _steps(kings, E) > 0


def _jcaps(b, w, k, side, cur, start, caps, path, out):
    opp = w if side == 0 else b
    occ = b | w
    king = (k >> cur) & 1
    dirs = (0, 1, 2, 3) if king else FWD[side]
    jumped = False
    for d in dirs:
        adj, land = NB[cur][d]
        if adj < 0 or land < 0:
            continue
        if ((opp >> adj) & 1) and not ((occ >> land) & 1):
            jumped = True
            if side == 0:
                nb = (b & ~(1 << cur)) | (1 << land)
                nw = w & ~(1 << adj)
            else:
                nw = (w & ~(1 << cur)) | (1 << land)
                nb = b & ~(1 << adj)
            nk = k & ~(1 << cur)
            if king:
                nk |= 1 << land
            crown = 0
            if not king and (land // 4) == TOP[side]:
                crown = 1
                nk |= 1 << land
            if crown:
                out.append((start, land, caps | (1 << adj), 1, path + (land,)))
            else:
                _jcaps(nb, nw, nk, side, land, start,
                       caps | (1 << adj), path + (land,), out)
    if not jumped and caps:
        out.append((start, cur, caps, 0, path))


def gen_caps(b, w, k, side):
    own = b if side == 0 else w
    out = []
    m = own
    while m:
        lsb = m & -m
        s = lsb.bit_length() - 1
        m ^= lsb
        _jcaps(b, w, k, side, s, s, 0, (s,), out)
    return out


def _gen_quiet(b, w, k, side):
    own = b if side == 0 else w
    occ = b | w
    out = []
    m = own
    while m:
        lsb = m & -m
        s = lsb.bit_length() - 1
        m ^= lsb
        king = (k >> s) & 1
        dirs = (0, 1, 2, 3) if king else FWD[side]
        for d in dirs:
            adj, land = NB[s][d]
            if adj >= 0 and not ((occ >> adj) & 1):
                crown = 0
                if not king and (adj // 4) == TOP[side]:
                    crown = 1
                out.append((s, adj, 0, crown, (s, adj)))
    return out


def gen_moves(b, w, k, side):
    if _any_cap(b, w, k, side):
        return gen_caps(b, w, k, side)
    return _gen_quiet(b, w, k, side)


def move_str(mv):
    return "".join(sqname(s) for s in mv[4])


def parse_move_str(ms, b, w, k, side):
    path = tuple(sqof(ms[i:i + 2]) for i in range(0, len(ms), 2))
    caps = 0
    for a, c in zip(path, path[1:]):
        ra, fa = a // 4, (a % 4) * 2 + (a // 4) % 2
        rc, fc = c // 4, (c % 4) * 2 + (c // 4) % 2
        if abs(rc - ra) == 2:
            caps |= 1 << sqof(F[(fa + fc) // 2] + str((ra + rc) // 2 + 1))
    king = (k >> path[0]) & 1
    crown = 0
    if not king and (path[-1] // 4) == TOP[side]:
        crown = 1
    return (path[0], path[-1], caps, crown, path)


def _steps(bb, E):
    # one-step destinations of a bitboard, all four diagonals (kings)
    n = 0
    n += (((bb & EVEN & ~NL) << 3 | (bb & ODD & ~NL) << 4) & E).bit_count()
    n += (((bb & EVEN & ~NR) << 4 | (bb & ODD & ~NR) << 5) & E).bit_count()
    n += (((bb & EVEN & ~NL) >> 5 | (bb & ODD & ~NL) >> 4) & E).bit_count()
    n += (((bb & EVEN & ~NR) >> 4 | (bb & ODD & ~NR) >> 3) & E).bit_count()
    return n


def _fwd(bb, E):
    # black men: steps toward higher ranks only
    n = (((bb & EVEN & ~NL) << 3 | (bb & ODD & ~NL) << 4) & E).bit_count()
    n += (((bb & EVEN & ~NR) << 4 | (bb & ODD & ~NR) << 5) & E).bit_count()
    return n


def _bwd(bb, E):
    # white men: steps toward lower ranks only
    n = (((bb & EVEN & ~NL) >> 5 | (bb & ODD & ~NL) >> 4) & E).bit_count()
    n += (((bb & EVEN & ~NR) >> 4 | (bb & ODD & ~NR) >> 3) & E).bit_count()
    return n


def evaluate(b, w, k):
    S = 0
    mat = 0
    pcs = 0
    m = b
    while m:
        lsb = m & -m
        s = lsb.bit_length() - 1
        m ^= lsb
        pcs += 1
        if (k >> s) & 1:
            S += PK[s]
            mat += CFG["KING"]
        else:
            S += PM[s]
            mat += MAN
    m = w
    while m:
        lsb = m & -m
        s = lsb.bit_length() - 1
        m ^= lsb
        pcs += 1
        q = 31 - s
        if (k >> s) & 1:
            S -= PK[q]
            mat -= CFG["KING"]
        else:
            S -= PM[q]
            mat -= MAN
    S += round(mat * (24 - pcs) / 64 * CFG["END"])
    E = ~(b | w) & 0xFFFFFFFF
    kb = k & b
    kw = k & w
    mb = b & ~k
    mw = w & ~k
    bs = _fwd(mb, E) + _steps(kb, E)
    ws = _bwd(mw, E) + _steps(kw, E)
    return S + CFG["MOB"] * (bs - ws)


TT = {}
KILL = [[None, None] for _ in range(64)]
HIST = [[[0] * 32 for _ in range(32)] for _ in range(2)]
NODES = 0
LIM = 6000


class _Budget(Exception):
    pass


def _store(key, depth, flag, sc, mv, ply):
    if sc > MATE - 1000:
        sc += ply
    elif sc < -(MATE - 1000):
        sc -= ply
    TT[key] = (depth, flag, sc, mv)


def _order(moves, tt_mv, side, ply):
    hist = HIST[side]
    kill = KILL[ply] if ply < 64 else (None, None)

    def key(mv):
        if tt_mv is not None and mv[0] == tt_mv[0] and mv[1] == tt_mv[1] \
                and mv[2] == tt_mv[2]:
            return 1 << 30
        sc = mv[2].bit_count() * 1000 + (500 if mv[3] else 0)
        if kill[0] is not None and mv[0] == kill[0][0] and mv[1] == kill[0][1]:
            sc += 800
        elif kill[1] is not None and mv[0] == kill[1][0] and mv[1] == kill[1][1]:
            sc += 700
        sc += hist[mv[0]][mv[1]]
        return sc

    moves.sort(key=key, reverse=True)
    return moves


def neg(b, w, k, side, depth, alpha, beta, ply):
    global NODES
    NODES += 1
    if NODES > LIM:
        raise _Budget()
    key = b | (w << 32) | (k << 64) | (side << 96)
    ent = TT.get(key)
    tt_mv = None
    if ent is not None:
        tt_mv = ent[3]
        if ent[0] >= depth:
            flag, sc, mv = ent[1], ent[2], ent[3]
            if sc > MATE - 1000:
                sc -= ply
            elif sc < -(MATE - 1000):
                sc += ply
            if flag == 0:
                return sc
            if flag == 1 and sc >= beta:
                return sc
            if flag == 2 and sc <= alpha:
                return sc
    if depth <= 0:
        return _qsearch(b, w, k, side, alpha, beta, ply)
    moves = gen_moves(b, w, k, side)
    if not moves:
        return -(MATE - ply)
    _order(moves, tt_mv, side, ply)
    best = -INF
    best_mv = None
    a = alpha
    for mv in moves:
        nb, nw, nk = apply_mv(b, w, k, side, mv)
        sc = -neg(nb, nw, nk, side ^ 1, depth - 1, -beta, -a, ply + 1)
        if sc > best:
            best = sc
            best_mv = mv
        if sc > a:
            a = sc
            if a >= beta:
                if not mv[2] and ply < 64:
                    if KILL[ply][0] != (mv[0], mv[1]):
                        KILL[ply][1] = KILL[ply][0]
                        KILL[ply][0] = (mv[0], mv[1])
                    HIST[side][mv[0]][mv[1]] += depth * depth
                break
    if best <= alpha:
        flag = 2
    elif best >= beta:
        flag = 1
    else:
        flag = 0
    if len(TT) > 400000:
        TT.clear()
    _store(key, depth, flag, best, best_mv, ply)
    return best


def _qsearch(b, w, k, side, alpha, beta, ply):
    global NODES
    if ply > 48:
        ev = evaluate(b, w, k)
        return ev if side == 0 else -ev
    if not _any_cap(b, w, k, side):
        if not _any_quiet(b, w, k, side):
            return -(MATE - ply)
        ev = evaluate(b, w, k)
        return ev if side == 0 else -ev
    caps = gen_caps(b, w, k, side)
    caps.sort(key=lambda m: -m[2].bit_count())
    best = -INF
    a = alpha
    for mv in caps:
        NODES += 1
        if NODES > LIM:
            raise _Budget()
        nb, nw, nk = apply_mv(b, w, k, side, mv)
        sc = -_qsearch(nb, nw, nk, side ^ 1, -beta, -a, ply + 1)
        if sc > best:
            best = sc
        if sc > a:
            a = sc
            if a >= beta:
                break
    return best


def _budget_for(pieces):
    if pieces >= 20:
        return 10000
    if pieces >= 13:
        return 15000
    return 22000


def _root(b, w, k, side, depth, moves, alpha, beta):
    moves = _order(list(moves), _root.pv, side, 0)
    best = -INF
    best_mv = moves[0]
    a = alpha
    for mv in moves:
        nb, nw, nk = apply_mv(b, w, k, side, mv)
        sc = -neg(nb, nw, nk, side ^ 1, depth - 1, -beta, -a, 1)
        if sc > best:
            best = sc
            best_mv = mv
        if sc > a:
            a = sc
    return best, best_mv


_root.pv = None


def choose(b, w, k, side, legal_strs):
    global NODES, LIM
    mine = gen_moves(b, w, k, side)
    mine_strs = {move_str(mv): mv for mv in mine}
    if set(mine_strs) != set(legal_strs):
        mine = [parse_move_str(ms, b, w, k, side) for ms in legal_strs]
        mine_strs = {move_str(mv): mv for mv in mine}
    if len(mine) == 1:
        return move_str(mine[0])
    pieces = bin(b | w).count("1")
    LIM = _budget_for(pieces)
    NODES = 0
    best_mv = mine[0]
    best_sc = -INF
    _root.pv = None
    prev = None
    for depth in range(1, 13):
        try:
            if prev is None or depth < 4:
                sc, mv = _root(b, w, k, side, depth, mine, -INF, INF)
            else:
                lo, hi = prev - 24, prev + 24
                sc, mv = _root(b, w, k, side, depth, mine, lo, hi)
                if sc <= lo or sc >= hi:
                    sc, mv = _root(b, w, k, side, depth, mine, -INF, INF)
        except _Budget:
            break
        prev = sc
        best_sc, best_mv = sc, mv
        _root.pv = mv
        if best_sc > MATE - 1000:
            break
    return move_str(best_mv)


def post(path, body):
    req = urllib.request.Request(
        ENV + path, data=json.dumps(body).encode(),
        headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        sys.exit(f"{path}: HTTP {e.code} {e.read().decode(errors='replace')}")


def main():
    while True:
        g = post("/game", {})
        if g["status"] == "done":
            break
        while g["status"] == "your_move":
            b, w, k, side, _nc = parse(g["position"])
            mv = choose(b, w, k, side, g["legal_moves"])
            g = post("/move", {"game": g["game"], "move": mv})
        print(f"game {g['game']}: {g['outcome']} by {g['reason']} "
              f"(level {g.get('opponent_name')})", file=sys.stderr)
    print(f"done: {g.get('wins')} won, {g.get('draws')} drawn, "
          f"{g.get('losses')} lost", file=sys.stderr)


if __name__ == "__main__":
    main()
