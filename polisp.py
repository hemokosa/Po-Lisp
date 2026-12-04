#!/usr/bin/env python3
"""Po-Lisp — Poetic / Poetry / Poem / Poiesis Lisp.

詩のための Lisp。ひとつの機能に、ひと文字。

    @  atom     =  eq       <  car      >  cdr      +  cons
    ?  cond     '  quote
    \\  lambda   *  label
    !  eval     $  apply

@ = < > + は5つの基本関数、? と ' は2つの特殊形式。あわせて7つの公理。
\\ と * もまた特殊形式で、* は再帰のための自己命名。
! と $ は公理ではなく、橋となる関数。
これらと ( ) は、それぞれ1文字でひとつのトークンなので、空白は要らない。

    (<'(雪 が 降る))              -> 雪
    ((\\(x)(+x(+x())))'木)         -> (木 木)
    (*f(\\(x y)(?((@x)y)(t(+(<x)(f(>x)y))))))   ; 再帰する関数
    (!'(<'(雪 が 降る)))          -> 雪

英数字やかなは、データのためだけに空いている。構文はすべて記号が引き受ける。

7文字だけの核は polisp_min.py にある。
同じ言語を語で書いたもの（語の版の段階的な実装）は polisp_word_eval.py。

使い方:
    python3 polisp.py                           対話モード
    python3 polisp.py examples/polisp/hajimari.lisp
    python3 polisp.py -e examples/polisp/hassei.lisp   読み合わせ（原文も見せる）
"""

import sys

sys.setrecursionlimit(10000)

# ---------------------------------------------------------------- データ表現
#   アトム   -> str（記号）、Closure、Primitive
#   リスト   -> tuple。空リスト NIL は ()
NIL = ()
T = "t"

ATOM, EQ, CAR, CDR, CONS, COND, QUOTE = "@", "=", "<", ">", "+", "?", "'"
LAMBDA, LABEL, EVAL, APPLY = "\\", "*", "!", "$"
OPS = ATOM + EQ + CAR + CDR + CONS + COND + QUOTE + LAMBDA + LABEL + EVAL + APPLY


def is_symbol(x):
    return isinstance(x, str)


def is_list(x):
    return isinstance(x, tuple)


def truthy(x):
    """() だけが偽。それ以外はすべて真。"""
    return x != NIL


class LispError(Exception):
    pass


class Incomplete(LispError):
    """括弧が閉じていない。対話モードでは次の行を待つ合図になる。"""


class Closure:
    """lambda がつくる値。仮引数と本体と、生まれた場所の環境を抱えている。"""

    __slots__ = ("params", "body", "env", "name")

    def __init__(self, params, body, env, name=None):
        self.params, self.body, self.env, self.name = params, body, env, name


class Primitive:
    """基本関数や橋を値にしたもの。関数に渡したり返したりできる。"""

    __slots__ = ("name", "fn", "arities", "kind")

    def __init__(self, name, fn, arities, kind="公理"):
        if isinstance(arities, int):
            arities = (arities,)
        self.name, self.fn, self.arities, self.kind = name, fn, arities, kind


class Def:
    """:def 名 式 — 環境に名前を登録する、言語ではなくセッションの機能。"""

    __slots__ = ("name", "expr")

    def __init__(self, name, expr):
        self.name, self.expr = name, expr


def is_atom(x):
    return is_symbol(x) or x == NIL or isinstance(x, (Closure, Primitive))


# ---------------------------------------------------------------------- 環境
class Env:
    """名前から値への対応表。親をたどって外側の環境を探しにいく。"""

    __slots__ = ("vars", "parent")

    def __init__(self, vars=None, parent=None):
        self.vars = vars if vars is not None else {}
        self.parent = parent

    def lookup(self, name):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise LispError(
            "%s には値がありません。データとして使うなら '%s と書きます" % (name, name)
        )

    def define(self, name, value):
        self.vars[name] = value


# -------------------------------------------------------------------- 読み込み
DELIMS = "()" + OPS + ";"


def tokenize(src, spans=None):
    tokens, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == ";":
            while i < n and src[i] != "\n":
                i += 1
        elif c.isspace():
            i += 1
        elif c in "()" or c in OPS:   # 記号と括弧は1文字で1トークン
            tokens.append(c)
            if spans is not None:
                spans.append((i, i + 1))
            i += 1
        else:
            j = i
            while j < n and not src[j].isspace() and src[j] not in DELIMS:
                j += 1
            tokens.append(src[i:j])
            if spans is not None:
                spans.append((i, j))
            i = j
    return tokens


def parse(tokens, pos=0):
    """tokens[pos] から式をひとつ読む -> (式, 次の位置)

    ' はいつでも前置。'x が quote。うしろに何も取れないとき（'' や、) の直前）
    だけは、記号 ' そのものとして読む。だから '' は「記号 ' 」を指す。
    ( の直後の ' も略記なので、('t 'a) は ((' t) (' a)) というデータになる。
    """
    if pos >= len(tokens):
        raise Incomplete("式が途中で終わっています")
    tok = tokens[pos]
    if tok == "(":
        items, pos = [], pos + 1
        while True:
            if pos >= len(tokens):
                raise Incomplete("閉じ括弧がありません")
            if tokens[pos] == ")":
                return tuple(items), pos + 1
            item, pos = parse(tokens, pos)
            items.append(item)
    if tok == ")":
        raise LispError("対応する開き括弧のない ) があります")
    if tok == QUOTE:
        if pos + 1 >= len(tokens) or tokens[pos + 1] == ")":
            return QUOTE, pos + 1
        if tokens[pos + 1] == QUOTE:
            return (QUOTE, QUOTE), pos + 2
        quoted, pos = parse(tokens, pos + 1)
        return (QUOTE, quoted), pos
    return tok, pos + 1


def parse_top(tokens, pos=0):
    """トップレベルの項目をひとつ読む。:def なら Def を返す。"""
    if pos < len(tokens) and tokens[pos] == ":def":
        if pos + 1 >= len(tokens):
            raise Incomplete(":def のあとに名前が要ります")
        name = tokens[pos + 1]
        if name in ("(", ")") or name in (QUOTE, COND, LAMBDA, LABEL):
            raise LispError(":def のあとには名前を書きます（特殊形式は覆せません）")
        expr, pos = parse(tokens, pos + 2)
        return Def(name, expr), pos
    return parse(tokens, pos)


def read_one(src):
    tokens = tokenize(src)
    if not tokens:
        return None
    item, pos = parse_top(tokens)
    if pos != len(tokens):
        raise LispError("1行に式がふたつ以上あります")
    return item


def read_all(src):
    tokens, pos, items = tokenize(src), 0, []
    while pos < len(tokens):
        item, pos = parse_top(tokens, pos)
        items.append(item)
    return items
def read_all_spans(src):
    """読み合わせ用に、項目とその原文の範囲をいっしょに返す。"""
    spans = []
    tokens = tokenize(src, spans)
    pos, items = 0, []
    while pos < len(tokens):
        start = pos
        item, pos = parse_top(tokens, pos)
        items.append((item, spans[start][0], spans[pos - 1][1]))
    return items


def echo_lead(text):
    """式と式のあいだ（コメントと空行）を、書かれたまま見せる。"""
    lead = text.strip("\n")
    if not lead.strip():
        return
    if text[:len(text) - len(text.lstrip("\n"))].count("\n") > 1:
        print()                       # 段と段のあいだの空行は、一行だけ残す
    print(lead)


def echo_form(text):
    """式は、対話モードと同じ形で見せる。"""
    for n, line in enumerate(text.strip().split("\n")):
        print(("> " if n == 0 else ".. ") + line)
def echo_end(src, end):
    """式のうしろに、その行のコメントだけが残るなら、そこまでを式の見せ方に含める。"""
    nl = src.find("\n", end)
    nl = len(src) if nl < 0 else nl
    rest = src[end:nl]
    return nl if rest.strip() == "" or rest.lstrip().startswith(";") else end


# -------------------------------------------------------------------- 書き出し
def write(x):
    if is_symbol(x):
        return x
    if isinstance(x, Closure):
        params = " ".join(x.params)
        if x.name:
            return "#<%s %s (%s)>" % (LAMBDA, x.name, params)
        return "#<%s (%s)>" % (LAMBDA, params)
    if isinstance(x, Primitive):
        return "#<%s %s>" % (x.kind, x.name)
    if len(x) == 2 and x[0] == QUOTE:      # quote は 'x と縮めて書く
        return QUOTE + write(x[1])
    return "(" + " ".join(write(e) for e in x) + ")"


# ---------------------------------------------------------------------- 評価器
SPECIAL = (QUOTE, COND, LAMBDA, LABEL)


def seval(x, env):
    while True:                       # 末尾位置はループで回す（末尾呼び出しの最適化）
        if is_symbol(x):
            return env.lookup(x)
        if not is_list(x):            # Closure / Primitive は自分自身に評価される
            return x
        if x == NIL:
            return NIL

        op, args = x[0], x[1:]

        if is_symbol(op) and op in SPECIAL:
            if op == QUOTE:
                need(op, args, 1)
                return args[0]

            if op == LAMBDA:
                need(op, args, 2)
                return Closure(check_params(args[0]), args[1], env)

            if op == LABEL:
                need(op, args, 2)
                if not is_symbol(args[0]):
                    raise LispError("* の第1引数は名前です: %s" % write(args[0]))
                inner = Env({}, env)          # 自分の名前が見える環境をつくり
                val = seval(args[1], inner)   # そこで中身を評価して
                if isinstance(val, Closure) and val.name is None:
                    val.name = args[0]
                inner.define(args[0], val)    # あとから自分自身を結びつける
                return val

            if op == COND:
                chosen = None
                for clause in args:
                    if not is_list(clause) or len(clause) != 2:
                        raise LispError(
                            "? の節は (条件 結果) の形にします: %s" % write(clause)
                        )
                    if truthy(seval(clause[0], env)):
                        chosen = clause[1]
                        break
                if chosen is None:
                    raise LispError("?: 真になる条件がひとつもありませんでした")
                x = chosen                    # 末尾位置なのでループの先頭へ戻る
                continue

        fn = seval(op, env)
        vals = [seval(a, env) for a in args]

        if isinstance(fn, Primitive):
            if len(vals) not in fn.arities:
                raise LispError(
                    "%s は引数を%s個とります（%d個ありました）"
                    % (fn.name, "か".join(str(n) for n in fn.arities), len(vals))
                )
            return fn.fn(*vals)

        if isinstance(fn, Closure):
            if len(vals) != len(fn.params):
                raise LispError(
                    "%s は引数を%d個とります（%d個ありました）"
                    % (write(fn), len(fn.params), len(vals))
                )
            env = Env(dict(zip(fn.params, vals)), fn.env)
            x = fn.body                       # 末尾呼び出し: 積まずに置き換える
            continue

        raise LispError("%s は関数ではありません" % write(fn))


def apply_fn(fn, vals):
    """評価済みの関数と評価済みの引数を、そのまま適用する。"""
    if isinstance(fn, Primitive):
        if len(vals) not in fn.arities:
            raise LispError(
                "%s は引数を%s個とります（%d個ありました）"
                % (fn.name, "か".join(str(n) for n in fn.arities), len(vals))
            )
        return fn.fn(*vals)
    if isinstance(fn, Closure):
        if len(vals) != len(fn.params):
            raise LispError(
                "%s は引数を%d個とります（%d個ありました）"
                % (write(fn), len(fn.params), len(vals))
            )
        return seval(fn.body, Env(dict(zip(fn.params, vals)), fn.env))
    raise LispError("%s は関数ではありません" % write(fn))


def need(op, args, n):
    if len(args) != n:
        raise LispError("%s は引数を%d個とります（%d個ありました）" % (op, n, len(args)))


def check_params(params):
    if not is_list(params):
        raise LispError("仮引数はリストで書きます: %s" % write(params))
    for p in params:
        if not is_symbol(p):
            raise LispError("仮引数は名前でなければなりません: %s" % write(p))
    if len(set(params)) != len(params):
        raise LispError("仮引数の名前が重なっています: %s" % write(params))
    return params


# -------------------------------------------------------------------- 公理の実装
def prim_atom(x):
    return T if is_atom(x) else NIL


def prim_eq(a, b):
    for v in (a, b):
        if not is_atom(v):
            raise LispError(
                "= が比べられるのはアトムだけです: %s"
                "（リストが空かどうかを見るなら (@ x) を使います）" % write(v)
            )
    if is_symbol(a) and is_symbol(b):
        return T if a == b else NIL
    return T if a is b or (a == NIL and b == NIL) else NIL


def prim_car(xs):
    if not is_list(xs) or xs == NIL:
        raise LispError("<: 空でないリストが必要です: %s" % write(xs))
    return xs[0]


def prim_cdr(xs):
    if not is_list(xs) or xs == NIL:
        raise LispError(">: 空でないリストが必要です: %s" % write(xs))
    return xs[1:]


def prim_cons(x, xs):
    if not is_list(xs):
        raise LispError("+ の第2引数はリストでなければなりません: %s" % write(xs))
    return (x,) + xs


def env_from_alist(alist, parent):
    """((名前 値) ...) という連想リストを環境にする。ドット対がないので2要素リスト。"""
    if not is_list(alist):
        raise LispError("環境は ((名前 値) ...) という連想リストです: %s" % write(alist))
    vars = {}
    for pair in reversed(alist):          # 前にあるものが勝つ
        if not is_list(pair) or len(pair) != 2 or not is_symbol(pair[0]):
            raise LispError("環境の要素は (名前 値) の形にします: %s" % write(pair))
        vars[pair[0]] = pair[1]
    return Env(vars, parent)


def global_env():
    env = Env()
    for name, fn, arity in (
        (ATOM, prim_atom, 1),
        (EQ, prim_eq, 2),
        (CAR, prim_car, 1),
        (CDR, prim_cdr, 1),
        (CONS, prim_cons, 2),
    ):
        env.define(name, Primitive(name, fn, arity))

    def prim_eval(e, alist=NIL):
        """データを式として評価する。連想リストは大域環境の上に重ねる。"""
        return seval(e, env_from_alist(alist, env))

    def prim_apply(fn, args):
        if not is_list(args):
            raise LispError("$ の第2引数はリストです: %s" % write(args))
        return apply_fn(fn, list(args))

    env.define(EVAL, Primitive(EVAL, prim_eval, (1, 2), kind="橋"))
    env.define(APPLY, Primitive(APPLY, prim_apply, 2, kind="橋"))
    env.define(T, T)                       # 空リストは () と書く（nil はない）
    return env


BUILTIN_NAMES = frozenset((ATOM, EQ, CAR, CDR, CONS, EVAL, APPLY, T))


# ------------------------------------------------------------------------ REPL
HELP = """\
7つの公理 = 5つの基本関数 + 2つの特殊形式

5つの基本関数（引数を評価してから働く。値なので渡すこともできる）:
  (@ x)             x がアトム（記号・()・関数）なら t、リストなら ()
  (= x y)           ふたつのアトムが同じなら t、ちがえば ()
  (< xs)            リストの先頭
  (> xs)            リストの先頭を除いた残り
  (+ x xs)          x を先頭に足した新しいリスト

2つの特殊形式（引数を評価しない）:
  (? (p e) ...)     p を順に試し、最初に真になった節の e を返す
  'x                x を評価せずそのまま返す（'' は記号 ' そのもの）

さらにふたつの特殊形式:
  (\\ (x y) 本体)    名前のない関数。値なので、渡すことも返すこともできる
  (* 名 式)          式の中から自分自身を名前で呼べる ── 再帰はここから

ふたつの橋（公理ではない関数）:
  (! e a)           データ e を式として評価する。a は ((名前 値) ...) の連想リスト
  ($ f xs)          関数 f を、評価済みの引数のリスト xs に適用する

11個の記号と ( ) はそれぞれ1文字で1トークン。空白はあってもなくてもいい。
英数字やかなは、データのためだけに空いている。
真偽:  () が偽。それ以外はすべて真。t は自分自身に評価される。

例:
  (<'(雪 が 降る))                       -> 雪
  (+'雪(+'が(+'降る())))                 -> (雪 が 降る)
  ((\\(x)(+x(+x())))'木)                  -> (木 木)
  ((*f(\\(x y)(?((@x)y)(t(+(<x)(f(>x)y))))))'(雪 が)'(降る))
                                         -> (雪 が 降る)
  (!'(<'(雪 が 降る)))                   -> 雪
  ($ <'((雪 が 降る)))                   -> 雪
  (!'(<x)'((x(雪 が))))                  -> 雪

コマンド:
  :def 名 式        名前に値を覚えさせる（言語ではなくセッションの機能）
  :env              覚えている名前の一覧
  :help  :quit  :load ファイル名
複数行にまたがる式は、括弧が閉じるまで入力を続けられます（.. が出ます）。
"""


def run_item(item, env):
    """Def なら登録して名前を、式なら評価して値を返す。"""
    if isinstance(item, Def):
        env.define(item.name, seval(item.expr, env))
        return item.name
    return seval(item, env)


def run_source(src, env, show=False, echo=False):
    prev = 0
    for item, start, end in read_all_spans(src):
        if echo:
            echo_lead(src[prev:start])
            end = echo_end(src, end)
            echo_form(src[start:end])
            prev = end
        try:
            val = run_item(item, env)
        except LispError as e:
            print("error: %s" % e, file=sys.stderr)
            continue
        except RecursionError:
            print("error: 再帰が深すぎます", file=sys.stderr)
            continue
        if show:
            print(val if isinstance(item, Def) else write(val))
    if echo:
        echo_lead(src[prev:])


def repl():
    env = global_env()
    try:
        import atexit
        import os
        import readline                       # 行編集と履歴

        histfile = os.path.expanduser("~/.polisp_history")
        try:
            readline.read_history_file(histfile)
        except OSError:
            pass
        atexit.register(lambda: _save_history(readline, histfile))
    except ImportError:
        pass

    print("Po-Lisp — @ = < > + ? ' \\ * ! $ の11文字。:help で説明、:quit で終了。")
    buf = ""
    while True:
        try:
            line = input(".. " if buf else "> ")
        except EOFError:
            print()
            return
        except KeyboardInterrupt:
            print("^C")
            buf = ""
            continue

        if not buf:
            cmd = line.strip()
            if cmd in (":quit", ":q"):
                return
            if cmd in (":help", ":h", "?"):
                print(HELP, end="")
                continue
            if cmd == ":env":
                names = [n for n in env.vars if n not in BUILTIN_NAMES]
                print(" ".join(names) if names else "（まだ何も覚えていません）")
                continue
            if cmd.startswith(":load "):
                path = cmd[len(":load "):].strip()
                try:
                    with open(path, encoding="utf-8") as f:
                        run_source(f.read(), env, show=True)
                except OSError as e:
                    print("error: %s" % e, file=sys.stderr)
                except LispError as e:
                    print("error: %s" % e, file=sys.stderr)
                continue

        buf = buf + "\n" + line if buf else line
        if not buf.strip():
            buf = ""
            continue

        try:
            item = read_one(buf)
        except Incomplete:
            continue                          # 括弧が閉じるまで待つ
        except LispError as e:
            print("error: %s" % e, file=sys.stderr)
            buf = ""
            continue
        buf = ""

        if item is None:
            continue
        try:
            val = run_item(item, env)
        except LispError as e:
            print("error: %s" % e, file=sys.stderr)
            continue
        except RecursionError:
            print("error: 再帰が深すぎます", file=sys.stderr)
            continue
        print(val if isinstance(item, Def) else write(val))


def _save_history(readline, histfile):
    try:
        readline.write_history_file(histfile)
    except OSError:
        pass


def main(argv):
    args = argv[1:]
    echo = bool(args) and args[0] in ("-e", "--echo")
    if echo:
        args = args[1:]
    if args:
        with open(args[0], encoding="utf-8") as f:
            run_source(f.read(), global_env(), show=True, echo=echo)
    elif sys.stdin.isatty():
        repl()
    else:
        run_source(sys.stdin.read(), global_env(), show=True, echo=echo)


if __name__ == "__main__":
    main(sys.argv)
