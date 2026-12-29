#!/usr/bin/env python3
"""QLever 查询构造与响应解析（plan_spec S3.3、S7）。

查询形态按 S7 实测口径固定：
  - 必须显式声明 PREFIX；QLever 不支持 `SERVICE wikibase:label`
  - 只取 truthy 直连语句（wdt:）且宾语为实体（wd:），保证三元组全为 Q../P.. 形式
  - 标签用 rdfs:label + FILTER(lang(?lab)="hi")，同批再取 en 作回退

答案 QID 不参与任何查询：本模块所有函数只接受 seed_qid / 由 seed 扩展出的邻居 QID，
没有任何以 answer_qids 为入参的查询构造路径。
"""

PREFIX_WD = "http://www.wikidata.org/entity/"
PREFIX_WDT = "http://www.wikidata.org/prop/direct/"

PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

HOP1_ROW_LIMIT = 5000      # 单种子 1 跳出边上限（实测中位 32、最大 550，上限仅防异常）
HOP2_ROW_LIMIT = 2000      # 单种子 2 跳路径行上限（控制响应体积与请求预算）
HOP2_MAX_MIDS = 80         # 参与 2 跳展开的邻居上限，按 (谓词 QID, 宾语 QID) 排序截断
LABEL_BATCH = 200          # 标签批量取值的 QID 数/请求
# 标签语言优先级（v1.1.2）：hi 优先 → en 回退 → mul（多语言默认标签）兜底。
# mul 用于只有语言中立标签的条目（如 Q109135 仅 "Trainspotting"@mul），
# 若不取 mul，这类种子在记录里会是无标签状态。
LABEL_LANGS = ("hi", "en", "mul")


def _values(qids, var):
    return f"VALUES {var} {{ " + " ".join("wd:" + q for q in qids) + " }"


def hop1_query(seed_qid):
    """1 跳：种子的全部 truthy 出边（宾语限实体）。"""
    return (PREFIXES +
            "SELECT ?p ?o WHERE {\n"
            f"  wd:{seed_qid} ?p ?o .\n"
            f'  FILTER(STRSTARTS(STR(?p), "{PREFIX_WDT}"))\n'
            f'  FILTER(STRSTARTS(STR(?o), "{PREFIX_WD}"))\n'
            f"}} LIMIT {HOP1_ROW_LIMIT}")


def hop2_query(seed_qid, mids):
    """2 跳：种子 -> 邻居 -> 邻居的出边。邻居集合用 VALUES 限定，避免无界 join。

    只返回 (o1, p2, o2)，种子到 o1 的谓词 p1 由 1 跳响应补齐（同一份边集，去重后等价）。
    """
    assert mids, "hop2_query 需要至少一个邻居 QID"
    return (PREFIXES +
            "SELECT ?o1 ?p2 ?o2 WHERE {\n"
            f"  {_values(mids, '?o1')}\n"
            f"  wd:{seed_qid} ?p1 ?o1 .\n"
            f'  FILTER(STRSTARTS(STR(?p1), "{PREFIX_WDT}"))\n'
            "  ?o1 ?p2 ?o2 .\n"
            f'  FILTER(STRSTARTS(STR(?p2), "{PREFIX_WDT}"))\n'
            f'  FILTER(STRSTARTS(STR(?o2), "{PREFIX_WD}"))\n'
            f"}} LIMIT {HOP2_ROW_LIMIT}")


def label_query(qids):
    """标签：rdfs:label 取 hi / en / mul 三种语言，按 hi → en → mul 回退（S7 实测形态）。"""
    assert qids, "label_query 需要至少一个 QID"
    cond = ' || '.join(f'lang(?lab) = "{lang}"' for lang in LABEL_LANGS)
    return (PREFIXES +
            "SELECT ?s ?lab WHERE {\n"
            f"  {_values(qids, '?s')}\n"
            "  ?s rdfs:label ?lab .\n"
            f"  FILTER({cond})\n"
            "}")


# ---------------- 解析 ----------------

def parse_tsv(text):
    """把 SPARQL TSV 解析为 dict 行列表；IRI 去掉 <>，字面量保留原 token。"""
    lines = text.split("\n")
    if not lines or not lines[0].startswith("?"):
        return []
    header = [h[1:] for h in lines[0].split("\t")]
    rows = []
    for line in lines[1:]:
        if not line:
            continue
        cells = line.split("\t")
        rows.append({header[i]: cells[i] for i in range(min(len(header), len(cells)))})
    return rows


def token_to_iri(tok):
    if tok.startswith("<") and tok.endswith(">"):
        return tok[1:-1]
    return tok


def token_to_literal(tok):
    """TSV 字面量：`"text"@hi` 或 `"text"`。返回 (text, lang)。"""
    if not tok:
        return None, None
    if tok.startswith('"'):
        end = tok.rfind('"')
        text = tok[1:end].replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")
        rest = tok[end + 1:]
        lang = rest[1:] if rest.startswith("@") else None
        return text, lang
    return tok, None


def qid_of(iri):
    return iri.rsplit("/", 1)[-1]


def is_entity_iri(iri):
    return iri.startswith(PREFIX_WD) and iri[len(PREFIX_WD):].startswith("Q")


def is_prop_iri(iri):
    return iri.startswith(PREFIX_WDT) and iri[len(PREFIX_WDT):].startswith("P")


def parse_hop1(text):
    """返回 [(p_qid, o_qid)]，仅保留 P.. 谓词 + Q.. 宾语。"""
    edges = []
    for row in parse_tsv(text):
        p, o = token_to_iri(row["p"]), token_to_iri(row["o"])
        if is_prop_iri(p) and is_entity_iri(o):
            edges.append((qid_of(p), qid_of(o)))
    return edges


def parse_hop2(text):
    """返回 [(o1_qid, p2_qid, o2_qid)]，仅保留 P.. 谓词 + Q.. 宾语。"""
    edges = []
    for row in parse_tsv(text):
        o1, p2, o2 = (token_to_iri(row["o1"]), token_to_iri(row["p2"]), token_to_iri(row["o2"]))
        if is_entity_iri(o1) and is_prop_iri(p2) and is_entity_iri(o2):
            edges.append((qid_of(o1), qid_of(p2), qid_of(o2)))
    return edges


def parse_labels(text):
    """返回 {qid: {"hi": str|None, "en": str|None, "mul": str|None}}。"""
    out = {}
    for row in parse_tsv(text):
        q = qid_of(token_to_iri(row["s"]))
        text_val, lang = token_to_literal(row["lab"])
        if lang not in LABEL_LANGS:
            continue
        slot = out.setdefault(q, {lang: None for lang in LABEL_LANGS})
        if slot[lang] is None:
            slot[lang] = text_val
    return out


def mids_for_expansion(hop1_edges, max_mids=HOP2_MAX_MIDS):
    """把 1 跳边压缩为待展开邻居列表：按 (谓词 QID 数字序, 宾语 QID 数字序) 稳定排序后截断。"""
    def key(pair):
        p, o = pair
        return (int(p[1:]) if p[1:].isdigit() else 0, int(o[1:]) if o[1:].isdigit() else 0)
    seen, mids = set(), []
    for p, o in sorted(hop1_edges, key=key):
        if o in seen:
            continue
        seen.add(o)
        mids.append(o)
        if len(mids) >= max_mids:
            break
    return mids
