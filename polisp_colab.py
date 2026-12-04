"""Google Colab（と Jupyter）で Po-Lisp を書くための、セルの魔法。

    %load_ext polisp_colab

    %%polisp                 セルの中身を、本体（11文字）で走らせる
    %%polisp -e              読み合わせ。注釈と式も一緒に出す
    %%polisp --reset         覚えた :def を忘れてから走らせる
    %polisp examples/polisp/hassei.lisp      ファイルを走らせる
    %polisp -e examples/polisp/hassei.lisp   ファイルを読み合わせで

    %%polisp_min  %%polisp_word  %%polisp_word_lambda  %%polisp_word_eval
                             ほかの四つのインタプリタも、同じ書きかたで

:def で覚えたものは、セルをまたいで残る。インタプリタごとに別々に覚える。
"""

import importlib
import shlex

NAMES = ("polisp", "polisp_min", "polisp_word", "polisp_word_lambda", "polisp_word_eval")

_envs = {}


def run(name, line, cell=None):
    """line はフラグ（とファイル名）。cell が None なら、line のファイルを読む。"""
    mod = importlib.import_module(name)
    args = shlex.split(line)
    echo = any(a in ("-e", "--echo") for a in args)
    reset = "--reset" in args
    paths = [a for a in args if not a.startswith("-")]
    if cell is None:
        if not paths:
            print("使い方: %%%s ファイル名、またはセルの頭に %%%%%s" % (name, name))
            return
        with open(paths[0], encoding="utf-8") as f:
            src = f.read()
    else:
        src = cell
    if not hasattr(mod, "global_env"):         # 核と語の第一段は :def を持たない
        mod.run_source(src, show=True, echo=echo)
        return
    if reset or name not in _envs:
        _envs[name] = mod.global_env()
    mod.run_source(src, _envs[name], show=True, echo=echo)


def _magic(name):
    def magic(line, cell=None):
        run(name, line, cell)
    magic.__name__ = name
    magic.__doc__ = "Po-Lisp を %s で走らせる。-e で読み合わせ、--reset で忘れる。" % name
    return magic


def load_ipython_extension(ip):
    for name in NAMES:
        ip.register_magic_function(_magic(name), "line_cell", name)
