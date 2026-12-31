"""Conservative checks shared by live analysis and the full meeting reader."""

import re
from decimal import Decimal
import unicodedata

CN = "零〇一二两三四五六七八九十百千万亿"
DIGITS = dict(zip("零一二三四五六七八九〇两", [*range(10), 0, 2]))
UNITS = dict(zip("十百千万亿", [10, 100, 1000, 10000, 100000000]))


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def cn_int(token):
    """Read trailing digits as oral shorthand only for a trailing single digit."""
    if not any(ch in UNITS for ch in token):
        return {str(int("".join(str(DIGITS[ch]) for ch in token)))}
    total = part = n = 0
    for ch in token:
        if ch in DIGITS:
            n = n * 10 + DIGITS[ch]
        elif UNITS[ch] < 10000:
            part += (n or 1) * UNITS[ch]
            n = 0
        else:
            total += (part + n or 1) * UNITS[ch]
            part = n = 0
    values = {str(total + part + n)}
    if len(token) > 2 and token[-2] in "百千万亿" and n:
        values = {str(total + part + n * (UNITS[token[-2]] // 10))}
    return values


ARABIC = re.compile(r"([0-9]+(?:\.[0-9]+)?)([千万亿]?)")


def numerals(text):
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    for match in ARABIC.finditer(text):
        if len(match[1]) > 25:
            yield match[1]
            continue
        scaled = Decimal(match[1]) * UNITS.get(match[2], 1)
        yield format(scaled.normalize(), "f")


def values(text):
    text = compact(text)
    # ASR can omit the separator in e.g. “三万八 一年”.
    text = re.sub(r"(?<=[百千万亿][一二两三四五六七八九])一(?=年|个月|周|天|次|套|人|家)", "｜一", text)
    out = set(numerals(text))
    text = ARABIC.sub("｜", text)
    for token in re.findall(f"[{CN}]+", text):
        if len(token) > 30:
            continue
        repeated = re.fullmatch("(.+?)\\1+", token)
        if repeated and any(ch in UNITS for ch in repeated[1]):
            out |= cn_int(repeated[1])
        else:
            out |= cn_int(token)
    return out


# Two Han characters are a useful minimum for adjacent technical names. Generic
# modifiers may describe the work, not the name. Never "fix" a similar spelling.
NAMED = re.compile(
    r"([\u4e00-\u9fff]{2})(协议|協議|条款|條款|法案|法规|法規|认证|認證|专利|專利|模块|模組|接口|介面|芯片|晶片|框架|算法|引擎|插件|外掛|数据库|資料庫|编译器|编解码器|连接器|处理器|传感器|驅動程式|驱动程序)"
)
DESCRIPTIVE = re.compile(
    r"(?:现有|原有|目前|相关|具体|有关|其中|已有|其他|各个|每个|对应|所有|一个|调整|检查|调用|切换|接入|更换|使用|修改|所选|本次|上述|核对|核实|提供|数据|不同|付费|免费|这个|那个|所需|相应|.{1}[的个项])"
)
MONEY = r"人民币|人民幣|美元|美金|加元|日元|日圆|欧元|歐元|英镑|英鎊|港币|港幣|港元|新台币|新臺幣|台币|台幣|澳元|卢布|盧布|韩元|新加坡元|块钱|元|块|cny|rmb|usd|eur|hkd|jpy|twd|gbp|cad|rub|[$¥€£₽]"
EXACT_UNITS = rf"{MONEY}|公斤|千克|公克|克|毫克|吨|升|毫升|公里|米|厘米|毫米|平方(?:米|公里)|小时|小時|分钟|分鐘|秒|箱|件|台|套|瓶|包|天|个月|個月|周|年|个人|個人|人|名|位|kg|mg|ml|km|gb|mb|kb"
NUMERIC = rf"(?:[0-9]+(?:\.[0-9]+)?[千万亿]?|[{CN}]+)"
UNIT = re.compile(rf"({NUMERIC})({EXACT_UNITS})")
PREFIX = re.compile(rf"({MONEY})({NUMERIC})")
ALIASES = {
    "个人": "人",
    "個人": "人",
    "位": "人",
    "名": "人",
    "块钱": "元",
    "块": "元",
    "美金": "美元",
    "usd": "美元",
    "eur": "欧元",
    "cny": "人民币",
    "rmb": "人民币",
    "人民幣": "人民币",
    "千克": "公斤",
    "kg": "公斤",
    "公克": "克",
    "mg": "毫克",
    "ml": "毫升",
    "km": "公里",
    "小時": "小时",
    "分鐘": "分钟",
    "個月": "个月",
}


# Reject unbound currency labels as well as incorrect numeric pairs. A title
# cannot set a currency independently of the amount in the body.
CURRENCY_EDGE = re.compile(rf"(?:{NUMERIC})(?:{MONEY})|(?:{MONEY})(?:{NUMERIC})")
CURRENCY_WORD = re.compile(
    rf"(?:{MONEY.replace('|元|块|', '|')})|(?<!单)(?<!單)(?<!模)(?:元(?!宝|寶|素|数据|件|宇宙|旦)|块(?=[)。，]|$))"
)


def notation(text):
    return re.sub(rf"[(【](?:单位[:为]?|币种[:为]?|幣別[:為]?)?({MONEY})[)】]", r"\1", text)


def same_unit(text):
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    for n, u in [*UNIT.findall(text), *((n, u) for u, n in PREFIX.findall(text))]:
        if len(n) > 30:
            continue
        for v in values(n):
            yield v, ALIASES.get(u, u)


def grounded(text, source, *, quantities=True):
    """Conservative checks for names, selected units and numeric evidence.
    Reject the unsupported point. Do not infer phonetic repairs or an ASR accuracy score.
    """
    src = compact(source)
    words = compact(text)
    for term in NAMED.finditer(words):
        if term[0] not in src and not DESCRIPTIVE.fullmatch(term[1]):
            return False
    if not quantities:
        return True
    if any(t not in src for t in re.findall(r"[a-z][a-z0-9._-]*[a-z0-9]", words)):
        return False
    supported = values(source)
    for n in numerals(words):
        if n not in supported:
            return False
    stated = notation(words)
    if CURRENCY_WORD.search(CURRENCY_EDGE.sub("｜", stated)):
        return False
    measures = set(same_unit(notation(src)))
    for n, unit in same_unit(stated):
        if (
            n == "1"
            and unit in {"周", "个月", "年", "天"}
            and "一" + unit in words
            and "1" + unit not in words
        ):
            continue
        if (n, unit) not in measures:
            return False
    words = ARABIC.sub("｜", words)
    for m in re.finditer(
        rf"([{CN}]+)(?:元|块|万元|题|道|件|项|台|份|个|条|单|页|家|笔|次|天|个月|周|年|套|批|人|％|%|席|张|组|分|遍|名|轮|節|节|点|萬|港币|美元)",
        words,
    ):
        if len(m[1]) > 30 or (m[1] != "一" and not (values(m[1]) & supported)):
            return False
    return True
