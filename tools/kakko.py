#!/usr/bin/env python3
"""ルーセル『新アフリカの印象』から、括弧の構造だけを取り出して Po-Lisp のデータにする。

Princeton 版（Mark Ford 訳、仏英対訳）の EPUB を読む。偶数頁がフランス語の原文。
語はすべて捨て、括弧と括弧のあいだの言葉はひとつの「句」に、脚注はひとつの「注」にする。

ルーセルは括弧の深さを括弧の数で書く。二段目は ((、五段目は (((((。
だから「((」は二つの括弧ではなく、二段目の括弧ひとつとして読む。
同じ位置で何段かまとめて閉じるときは )))))) のように続くので、上の段から崩して割り当てる。

使い方:
    python3 tools/kakko.py 新アフリカの印象.epub          構造を :def 歌一 … の木として
    python3 tools/kakko.py --text 新アフリカの印象.epub   カッコ列を、書かれたままの文字で
    python3 tools/kakko.py --runs 新アフリカの印象.epub   カッコ列を、:def 列一 … のデータとして
"""

import html
import re
import sys
import zipfile

FR = set("le la les des du de qui que est une un et au aux dont sur dans pour par "
         "se sa son ses ce cette il elle on ne pas plus quand où".split())
EN = set("the a an of and that which is to in for with by as his her its it on not "
         "when where from who what".split())

NOTE_MARK = "¤"


def clean(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ").strip()


def french_lines(src):
    """偶数頁から、本文の行と脚注の行を順に取り出す。
    頁送りの区切りが抜けている箇所があるので、頁番号の錨を一行ずつ追う。"""
    out, page = [], None
    for m in re.finditer(r'id="page_(\d+)"|<p class="([^"]+)">(.*?)</p>', src, re.S):
        if m.group(1):
            page = int(m.group(1))
            continue
        cls, t = m.group(2), m.group(3)
        anchor = re.search(r'id="page_(\d+)"', t)
        if anchor:
            page = int(anchor.group(1))
        if cls not in ("para", "para1", "footnote3", "footnote3a", "footnote4"):
            continue
        if page is None or page % 2:
            continue
        # 本文の脚注番号だけを印にする（Napoléon Ier の er などは残す）
        t = re.sub(r'<sup>\s*(?:<a[^>]*/>\s*)?<a href[^>]*>\d+</a>\s*</sup>',
                   " %s " % NOTE_MARK, t, flags=re.S)
        if cls.startswith("footnote3"):
            t = re.sub(r'^\s*<a[^>]*/>\s*<a[^>]*>\d+\.</a>', "", t)
        text = clean(t)
        words = re.findall(r"[a-z’']+", text.lower())
        if re.match(r"^\d+\s", text):                     # 訳者の注（行番号で始まる）
            continue
        if sum(w in EN for w in words) >= 3 and not any(w in FR for w in words):
            continue                                       # 英語の注の続き
        kind = "body" if cls.startswith("para") else (
            "note" if cls.startswith("footnote3") else "cont")
        out.append((kind, text))
    return out


def streams(lines):
    """本文の流れと、脚注ごとの流れに分ける。"""
    body, notes = [], []
    for kind, t in lines:
        if kind == "body":
            body.append(t)
        elif kind == "note":
            notes.append([t])
        elif notes:
            notes[-1].append(t)
    return " / ".join(body), [" / ".join(n) for n in notes]


def parse(text, notes, problems):
    root = []
    stack = [(0, root)]
    for m in re.finditer(r"\(+|\)+|%s|[^()%s]+" % (NOTE_MARK, NOTE_MARK), text):
        x = m.group(0)
        if x[0] == "(":
            n = len(x)
            while n > 0:
                level = stack[-1][0] + 1
                if n < level:
                    problems.append(("開きの段が合わない", x))
                    level = n
                node = []
                stack[-1][1].append(node)
                stack.append((level, node))
                n -= level
        elif x[0] == ")":
            n = len(x)
            while n > 0 and len(stack) > 1:
                if n < stack[-1][0]:
                    problems.append(("閉じの段が合わない", x))
                    break
                n -= stack.pop()[0]
            if n > 0 and len(stack) == 1:
                problems.append(("閉じが余る", x))
        elif x == NOTE_MARK:
            note = next(notes, None)
            stack[-1][1].append(("注", parse(note, iter(()), problems) if note else []))
        elif re.search(r"\w", x):
            if not (stack[-1][1] and stack[-1][1][-1] == "句"):
                stack[-1][1].append("句")
    if len(stack) > 1:
        problems.append(("閉じていない", "(" * stack[-1][0]))
    return root


def title(src):
    """最初の h2a（と h3）がフランス語の題。"""
    h2 = re.search(r'<h2 class="h2a">(.*?)</h2>', src, re.S)
    return clean(h2.group(1)) if h2 else ""


def runs(text):
    """カッコと脚注の印だけを、書かれた順に。"""
    return re.findall(r"\(+|\)+|%s" % NOTE_MARK, text)


def text_lines(name, src, body, notes):
    out, k = [], 0
    for x in runs(body):
        if x == NOTE_MARK:
            k += 1
            x = "[注%d]" % k
        out.append(x)
    lines = ["歌%s　%s" % (name, title(src)), " ".join(out)]
    for k, note in enumerate(notes, 1):
        r = runs(note)
        if r:
            lines.append("  注%d　%s" % (k, " ".join(r)))
    return lines


def run_sexp(x):
    """( が三つなら (開 開 開)、) が三つなら (閉 閉 閉)。"""
    mark = "開" if x[0] == "(" else "閉"
    return "(" + " ".join([mark] * len(x)) + ")"


def runs_items(text, notes):
    """カッコ列の一項ずつ。脚注は (注 …) にまとめ、中のカッコもそこに入れる。"""
    out = []
    for x in runs(text):
        if x == NOTE_MARK:
            note = next(notes, "")
            out.append("(注" + "".join(" " + run_sexp(r) for r in runs(note)) + ")")
        else:
            out.append(run_sexp(x))
    return out


def wrap_items(head, items, width=88):
    """項の切れ目でだけ折り返す。"""
    lines, line = [], head + "'("
    for k, item in enumerate(items):
        piece = item + (")" if k == len(items) - 1 else "")
        if len(line) + 1 + len(piece) > width and not line.endswith("'("):
            lines.append(line)
            line = piece
        else:
            line = line + piece if line.endswith("'(") else line + " " + piece
    return lines + [line]


def sexp(x):
    if isinstance(x, tuple):
        return "(注" + "".join(" " + sexp(y) for y in x[1]) + ")"
    if isinstance(x, list):
        return "(" + " ".join(sexp(y) for y in x) + ")"
    return x


def wrap(s, width=88):
    lines, line = [], ""
    for word in s.split(" "):
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = line + " " + word if line else word
    return lines + [line]


def main(argv):
    args = argv[1:]
    mode = "tree"
    if args and args[0] in ("--text", "--runs"):
        mode, args = args[0][2:], args[1:]
    if len(args) != 1:
        print("使い方: python3 tools/kakko.py [--text|--runs] 新アフリカの印象.epub", file=sys.stderr)
        return 2
    with zipfile.ZipFile(args[0]) as z:
        chapters = sorted(n for n in z.namelist() if re.search(r"chapter0[1-4]\.html$", n))
        if len(chapters) != 4:
            print("四つの歌が見つかりません（Princeton 版の EPUB を渡してください）", file=sys.stderr)
            return 1
        for i, (name, path) in enumerate(zip("一二三四", chapters)):
            src = z.read(path).decode("utf-8")
            body, notes = streams(french_lines(src))
            problems = []
            tree = parse(body, iter(notes), problems)
            for p in problems:
                print("; 歌%s: %s %s" % (name, p[0], p[1]), file=sys.stderr)
            if mode == "text":
                if i:
                    print()
                print("\n".join(text_lines(name, src, body, notes)))
                continue
            if mode == "runs":
                lines = wrap_items(":def 列%s " % name, runs_items(body, iter(notes)))
            else:
                lines = wrap(":def 歌%s '%s" % (name, sexp(tree)))
            print(lines[0])
            for line in lines[1:]:
                print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
