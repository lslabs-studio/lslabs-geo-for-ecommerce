"""BM25 檢索（k1=1.5、b=0.75）。中文用字元二元組，英數取完整詞。"""
from __future__ import annotations

import math
import re
from collections import Counter

from .text import normalize

_RUN = re.compile(r"[a-z0-9]+(?:\.[0-9]+[a-z]*)*|[\u3400-\u9fff\uf900-\ufaff]+")


def tokenize(passage):
    tokens = []
    for run in _RUN.findall(normalize(passage, fold=True)):
        if run[0].isascii():
            tokens.append(run)
            # 「7h」同時留下數字本身，才能對上「7 小時」
            glued = re.match(r"(\d+(?:\.\d+)?)[a-z]+$", run)
            if glued:
                tokens.append(glued[1])
        elif len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def rank(query, documents, k1=1.5, b=0.75):
    """回傳 [(文件序號, 分數)]，分數高者在前，同分依原順序。"""
    bags = [Counter(tokenize(d)) for d in documents]
    if not bags:
        return []
    lengths = [sum(bag.values()) for bag in bags]
    average = sum(lengths) / len(lengths) or 1
    scores = [0.0] * len(bags)
    for term in sorted(set(tokenize(query))):
        seen = sum(term in bag for bag in bags)
        if not seen:
            continue
        idf = math.log(1 + (len(bags) - seen + 0.5) / (seen + 0.5))
        for i, bag in enumerate(bags):
            tf = bag[term]
            if tf:
                scores[i] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * lengths[i] / average))
    return sorted(((i, round(s, 6)) for i, s in enumerate(scores)), key=lambda x: (-x[1], x[0]))
