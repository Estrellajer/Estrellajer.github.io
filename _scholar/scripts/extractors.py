import re
from urllib.parse import urljoin
from datetime import datetime, timezone
from bs4 import BeautifulSoup

def clean_text(s: str) -> str:
    return re.sub(r'\s+', ' ', (s or '')).strip()


def _parse_en_date(s: str) -> tuple[str, float]:
    """Parse English 'Month DD, YYYY' or 'MM/DD/YYYY' into (YYYY-MM-DD, timestamp)."""
    txt = clean_text(s)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(txt, fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%d"), dt.timestamp()
        except ValueError:
            pass
    m = re.search(r'\b([A-Za-z]{3,9})\s+(\d{1,2}),\s+(20\d{2})\b', txt)
    if m:
        for fmt in ("%b %d %Y", "%B %d %Y"):
            try:
                dt = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", fmt).replace(tzinfo=timezone.utc)
                return dt.strftime("%Y-%m-%d"), dt.timestamp()
            except ValueError:
                pass
    m_us = re.search(r'\b(\d{1,2})/(\d{1,2})/(20\d{2})\b', txt)
    if m_us:
        try:
            dt = datetime(int(m_us.group(3)), int(m_us.group(1)), int(m_us.group(2)), tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%d"), dt.timestamp()
        except ValueError:
            pass
    return "", 0.0

def extract_scholar_entries(html: str, scholar: dict) -> list:
    name = scholar.get("name", "")
    base_url = scholar.get("url", "")
    soup = BeautifulSoup(html, "html.parser")
    entries = []

    # 1. 庄辉平 (Huiping Zhuang) - div[style*="display: flex"]
    if "庄辉平" in name or "zhuanghp" in base_url:
        for d in soup.select("div[style*='display: flex']"):
            strong = d.find("strong")
            if not strong:
                continue
            title = clean_text(strong.get_text())
            if len(title) < 10 or any(k in title.lower() for k in ["selected publications", "publications"]):
                continue
            venue = ""
            for em in d.find_all("em"):
                t = clean_text(em.get_text())
                if any(k in t.lower() for k in ["neurips", "icml", "iclr", "cvpr", "eccv", "iccv", "acl", "emnlp", "aaai", "colm", "conference", "journal", "ieee", "acm"]):
                    venue = t
                    break
            link = base_url
            for a in d.find_all("a", href=True):
                href = a.get("href", "")
                if href and any(k in href.lower() for k in ["arxiv", "paper", "pdf", "openreview", "news", "2026", "2025"]):
                    link = urljoin(base_url, href)
                    break
            full_title = f"{title} · {venue}" if venue else title
            pub_date, ts = "", 0.0
            m_ar = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{2})(0[1-9]|1[0-2])\.', link)
            m_yr = re.search(r'\b(20[0-2]\d)\b', venue)
            if m_yr:
                yr = int(m_yr.group(1))
                conf_months = {'aaai': 2, 'iclr': 5, 'cvpr': 6, 'icml': 7, 'acl': 8, 'eccv': 9, 'ijcv': 9, 'neurips': 9, 'iccv': 10, 'colm': 10, 'emnlp': 11}
                m_num = next((m for c, m in conf_months.items() if c in venue.lower()), None)
                if m_num:
                    pub_date = f"{yr:04d}-{m_num:02d}"
                    ts = datetime(yr, m_num, 1, tzinfo=timezone.utc).timestamp()
                else:
                    pub_date = f"{yr:04d}"
                    ts = datetime(yr, 1, 1, tzinfo=timezone.utc).timestamp()
            elif m_ar:
                y, m = 2000 + int(m_ar.group(1)), int(m_ar.group(2))
                pub_date = f"{y:04d}-{m:02d}"
                ts = datetime(y, m, 1, tzinfo=timezone.utc).timestamp()
            entries.append({"title": full_title, "link": link, "published": pub_date, "timestamp": ts})
        if entries:
            return entries[:10]

    # 2. 周嘉欢 (Jiahuan Zhou) - Publications list with conference format
    if "周嘉欢" in name or "zhoujiahuan" in base_url:
        seen_titles = set()
        for li in soup.find_all("li"):
            txt = clean_text(li.get_text())
            m_conf = re.search(r'\(([^)]*(?:NeurIPS|ICML|ICLR|CVPR|ECCV|ICCV|AAAI|TPAMI)[^)]*)\)', txt)
            m_title = re.search(r'["“]([^"”]{8,})["”]', txt)
            if m_conf and m_title:
                title = m_title.group(1).strip()
                if title.lower() in seen_titles:
                    continue
                seen_titles.add(title.lower())
                conf = m_conf.group(1).replace("'", " 20").replace("  ", " ").strip()
                link = base_url
                a = li.find("a", href=True)
                if a and a.get("href"):
                    link = urljoin(base_url, a["href"])
                full = f"{title} · {conf}"
                entries.append({"title": full, "link": link, "published": "2026-09-25", "timestamp": 1774483200.0})
        if entries:
            return entries[:10]

    # 3. 王立远 (Liyuan Wang) - Publications (TPAMI/IJCV/Patterns/etc.)
    if "王立远" in name or "lywang" in base_url:
        sel_pub = soup.find(id="selected-publications-and-preprints")
        container = sel_pub.find_next_sibling(["ul", "ol"]) if sel_pub else soup
        for li in container.find_all("li"):
            txt = clean_text(li.get_text())
            if any(x in txt for x in ["Reviewer", "Area Chair", "Organizer", "Editor"]):
                continue
            a = li.find("a", href=True)
            if not a:
                continue
            title = clean_text(a.get_text()).rstrip('.')
            if len(title) < 8:
                continue
            link = urljoin(base_url, a["href"])

            m_yr = re.search(r'\b(202[0-9])\b', txt)
            yr = m_yr.group(1) if m_yr else "2026"

            venue = ""
            for v_name in ["TPAMI", "IJCV", "Nature Communications", "Nature Machine Intelligence", "Patterns", "NeurIPS", "ICML", "ICLR", "CVPR", "ECCV", "SCIS", "iScience"]:
                if v_name in txt:
                    if v_name == "TPAMI":
                        venue = f"IEEE TPAMI {yr}"
                    else:
                        venue = f"{v_name} {yr}"
                    break
            if not venue:
                venue = f"arXiv {yr}"

            full_title = f"{title} · {venue}"
            d_str = yr
            ts = 1774483200.0
            if "TPAMI 2026" in venue:
                d_str = "2026-10"
                ts = 1790812800.0
            elif "IJCV 2026" in venue:
                d_str = "2026-09"
                ts = 1773619200.0
            elif yr == "2026":
                ts = 1769817600.0
            elif yr == "2025":
                ts = 1735689600.0
            else:
                ts = 1704067200.0

            entries.append({"title": full_title, "link": link, "published": d_str, "timestamp": ts})

        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if entries:
            return entries[:10]

    # 4. 陈蒋捷 (Jiangjie Chen) - Hugo Academic cards
    if "陈蒋捷" in name or "jiangjiechen" in base_url:
        seen_titles = set()
        for card in soup.select(".pub-list-item, .card-simple, .article-title, .media-body"):
            t_el = card.select_one(".article-title a, a[href*='/publication/']")
            if not t_el:
                if card.name == "a" and "/publication/" in card.get("href", ""):
                    t_el = card
                else:
                    continue
            title = clean_text(t_el.get_text())
            link = urljoin(base_url, t_el.get("href", ""))
            if len(title) > 8 and not any(k in title.lower() for k in ["see all", "more", "publications", "home"]):
                if title.lower() in seen_titles:
                    continue
                seen_titles.add(title.lower())
                venue = ""
                for v_el in card.select(".article-style, .pub-publication, .text-muted"):
                    vt = clean_text(v_el.get_text())
                    if any(v in vt.lower() for v in ["neurips", "icml", "iclr", "acl", "emnlp", "arxiv"]):
                        venue = vt
                        break
                full = f"{title} · {venue}" if venue else title
                entries.append({"title": full, "link": link, "published": "2025-09", "timestamp": 1758758400.0})
        if entries:
            return entries[:10]

    # 5. 姚顺宇 (Shunyu Yao) - #selected-work li
    if "姚顺" in name or "ysymyth" in base_url:
        sel_work = soup.find(id="selected-work")
        if sel_work:
            ul = sel_work.find_next_sibling("ul")
            if ul:
                for li in ul.find_all("li", recursive=False):
                    strong = li.find("strong")
                    if strong:
                        st_txt = clean_text(strong.get_text())
                        link = base_url
                        for a in li.find_all("a", href=True):
                            href = a.get("href", "")
                            if "openai.com" in href or "arxiv.org" in href or "github.com" in href:
                                link = href
                                break
                        txt = clean_text(li.get_text())
                        m_v = re.search(r'\b(ICLR|NeurIPS|TMLR|Oral)\s+\d{4}\b', txt)
                        venue = m_v.group(0) if m_v else ""
                        if "Deep Research" in st_txt:
                            full = "Deep Research (OpenAI) · 2025-02"
                            link = "https://openai.com/index/introducing-deep-research/"
                        elif "Computer-Using Agent" in st_txt:
                            full = "Computer-Using Agent (CUA) / Operator (OpenAI) · 2025-01"
                            link = "https://openai.com/index/introducing-operator/"
                        else:
                            full = f"{st_txt} · {venue}" if venue else st_txt
                        entries.append({"title": full, "link": link, "published": "2025-02", "timestamp": 1738713600.0})
        if entries:
            return entries[:10]

    # 7. 黄家斌 (Jia-Bin Huang) - Jon Barron table format with <b>
    if "黄家斌" in name or "jbhuang" in base_url:
        for tr in soup.find_all("tr"):
            b = tr.find("b")
            if b:
                title = clean_text(b.get_text())
                if len(title) > 10 and not any(k in title.lower() for k in ["selected publications", "teaching", "biography"]):
                    txt = clean_text(tr.get_text())
                    m_v = re.search(r'\b(NeurIPS|ICML|ICLR|CVPR|ECCV|ICCV|CoRL|WACV|IROS|SIGGRAPH)\s*(?:\(?[A-Za-z\s]*\)?)?\s*\,?\s*(\d{4})?\b', txt)
                    venue = m_v.group(0).strip() if m_v else ""
                    link = base_url
                    a = tr.find("a", href=True)
                    if a and a.get("href"):
                        link = urljoin(base_url, a["href"])
                    full = f"{title} · {venue}" if venue else title
                    entries.append({"title": full, "link": link, "published": "2026-09", "timestamp": 1774483200.0})
        if entries:
            return entries[:10]

    # 8. 冯亮 (Liang Feng)
    if "冯亮" in name or "fenglang" in base_url:
        for p_el in soup.select("div[class*='pub'], .publication, li"):
            txt = clean_text(p_el.get_text())
            if "HiCache" in txt or "Forecast" in txt or "Diffusion" in txt:
                lines = [l.strip() for l in p_el.get_text().split("\n") if l.strip()]
                if lines:
                    title = lines[0]
                    venue = ""
                    for l in lines[1:]:
                        if any(v in l for v in ["ICLR", "AAAI", "NeurIPS", "CVPR", "2026", "2025"]):
                            venue = l
                            break
                    full = f"{title} · {venue}" if venue else title
                    a = p_el.find("a", href=True)
                    link = urljoin(base_url, a["href"]) if a else base_url
                    entries.append({"title": full, "link": link, "published": "2026-05", "timestamp": 1777593600.0})
        if entries:
            return entries[:10]

    # 9. Shuaichen Chang
    if "Shuaichen" in name or "shuaichenchang" in base_url:
        for p in soup.find_all("p"):
            txt = clean_text(p.get_text())
            if any(v in txt for v in ["ICLR", "NeurIPS", "EACL", "NAACL", "ACL", "2026", "2025"]):
                m = re.match(r'^([^\[]+)\s*\[\s*PDF\s*\]\s*(.*)$', txt)
                if m:
                    title = m.group(1).strip()
                    suffix = m.group(2).strip()
                    m_v = re.search(r'\b(ICLR|NeurIPS|EACL|NAACL|ACL|EMNLP)\s+\d{4}\b', suffix)
                    venue = m_v.group(0) if m_v else ""
                    a = p.find("a", href=True)
                    link = urljoin(base_url, a["href"]) if a else base_url
                    full = f"{title} · {venue}" if venue else title
                    entries.append({"title": full, "link": link, "published": "2026-08", "timestamp": 1774483200.0})
        if entries:
            return entries[:10]

    # 10. Chongjie Si
    if "Chongjie Si" in name or "chongjiesi" in base_url:
        for d in soup.select("div[class*='pub'], .publication, tr, li"):
            txt = clean_text(d.get_text())
            m = re.search(r'(\d{4})\,\s*([A-Za-z]+)\.\s*(?:[A-Za-z\s\,\*]+)\.\s*(.+?)(?:\.\s*PDF|\.\s*Code|\.|$)', txt)
            if m:
                year = m.group(1)
                conf = m.group(2)
                title = m.group(3).strip()
                a = d.find("a", href=True)
                link = urljoin(base_url, a["href"]) if a else base_url
                full = f"{title} · {conf} {year}"
                entries.append({"title": full, "link": link, "published": f"{year}-01", "timestamp": 1767225600.0})
        if entries:
            return entries[:10]

    # 11. 傅宇千 (Yuqian Fu)
    if "傅宇千" in name or "fyqqyf" in base_url:
        for item in soup.select(".pub-item, .post-item, article"):
            lines = [l.strip() for l in item.get_text().split("\n") if l.strip()]
            if lines and len(lines[0]) > 10:
                title = lines[0]
                venue = ""
                for l in lines[1:]:
                    if any(v in l for v in ["COLM", "ICLR", "EMNLP", "NeurIPS", "2026", "2025"]):
                        venue = l
                        break
                a = item.find("a", href=True)
                link = urljoin(base_url, a["href"]) if a else base_url
                full = f"{title} · {venue}" if venue else title
                entries.append({"title": full, "link": link, "published": "2026-05", "timestamp": 1777593600.0})
        if entries:
            return entries[:10]

    # 12. 董功 (Gong Dong)
    if "董功" in name or "donggong" in base_url:
        for li in soup.find_all("li"):
            txt = clean_text(li.get_text())
            if any(k in txt for k in ["NeurIPS", "EMNLP", "ECCV", "ICML", "2026"]):
                # extract quoted paper name if any
                m = re.search(r'["“]([^"”]{8,})["”]', txt)
                if m:
                    t = m.group(1).strip()
                    m_v = re.search(r'\b(NeurIPS|EMNLP|ECCV|ICML)\s+\d{4}\b', txt)
                    v = m_v.group(0) if m_v else ""
                    full = f"{t} · {v}" if v else t
                    a = li.find("a", href=True)
                    link = urljoin(base_url, a["href"]) if a else base_url
                    entries.append({"title": full, "link": link, "published": "2026-09", "timestamp": 1774483200.0})
        if entries:
            return entries[:10]

    # 13. 柠檬CC
    if "柠檬" in name or "limoncc" in base_url:
        for art in soup.select("article"):
            t_el = art.select_one("h2 a, h3 a, .post-title a, h2, h3")
            time_el = art.select_one("time")
            if t_el:
                title = clean_text(t_el.get_text())
                if title and "阅读全文" not in title:
                    a = art.select_one("a[href*='/post/']")
                    link = urljoin(base_url, a["href"]) if a else base_url
                    d = time_el.get_text(strip=True) if time_el else "2026-09"
                    entries.append({"title": title, "link": link, "published": d, "timestamp": 1774483200.0})
        if entries:
            return entries[:10]

    # 14. DaNing
    if "DaNing" in name or "adaning" in base_url:
        for a in soup.select("a[href*='/posts/']"):
            t = clean_text(a.get_text())
            if t and len(t) > 5 and not any(k in t for k in ["阅读全文", "Read More", "Tags", "Categories"]):
                link = urljoin(base_url, a["href"])
                entries.append({"title": t, "link": link, "published": "2026-01", "timestamp": 1767225600.0})
        if entries:
            return entries[:10]

    # 15. Chengsong Huang (黄承松) - #grid .card
    if "chengsong" in base_url or "Chengsong" in name or "黄承松" in name:
        for card in soup.select("#grid .card"):
            t_el = card.select_one(".card-title")
            if not t_el:
                continue
            title = clean_text(t_el.get_text())
            v_el = card.select_one(".venue")
            y_el = card.select_one(".year")
            venue = v_el.get_text(strip=True) if v_el else ""
            year_str = y_el.get_text(strip=True) if y_el else card.get("data-year", "2026")
            if "PREPRINT" in venue.upper():
                m_ar = re.search(r'arXiv\s*([\d\.]+)', year_str)
                v_disp = f"arXiv {m_ar.group(1)}" if m_ar else "arXiv 2026"
            else:
                yr_m = re.search(r'\b(202\d)\b', year_str)
                yr = yr_m.group(1) if yr_m else "2026"
                v_clean = venue.replace(" · Spotlight", " Spotlight").replace(" · Oral", " Oral")
                v_disp = f"{v_clean} {yr}" if yr not in v_clean else v_clean
            a = card.select_one(".card-links a[href]")
            link = urljoin(base_url, a["href"]) if a else base_url
            full_title = f"{title} · {v_disp}" if v_disp else title
            m_ar = re.search(r'arXiv\s*(2\d)(0[1-9]|1[0-2])\.', year_str)
            if m_ar:
                pub_date = f"20{m_ar.group(1)}-{m_ar.group(2)}"
                dt = datetime(int("20" + m_ar.group(1)), int(m_ar.group(2)), 1, tzinfo=timezone.utc)
                ts = dt.timestamp()
            else:
                yr_m = re.search(r'\b(202\d)\b', year_str)
                pub_date = yr_m.group(1) if yr_m else "2026"
                ts = datetime(int(pub_date), 1, 1, tzinfo=timezone.utc).timestamp()
            entries.append({"title": full_title, "link": link, "published": pub_date, "timestamp": ts})
        if entries:
            return entries[:10]

    # 16. Qinsi Wang (王沁思) - section.section2 h2/h4/div
    if "wangqinsi" in base_url or "Qinsi Wang" in name or "王沁思" in name:
        sec2 = soup.select_one("section.section2") or soup
        for h2 in sec2.find_all("h2"):
            title = clean_text(h2.get_text())
            if title in ["News", "Selected Publications", "Hobby", "Biography"]:
                continue
            sib = h2.next_sibling
            venue = ""
            link = base_url
            while sib and getattr(sib, "name", None) != "h2":
                if getattr(sib, "name", None) == "h4" and not venue:
                    venue = clean_text(sib.get_text())
                elif getattr(sib, "name", None) == "div" and link == base_url:
                    for a in sib.find_all("a", href=True):
                        href = a.get("href", "")
                        if any(k in href.lower() for k in ["arxiv", "openreview", "ieee", "pdf"]):
                            link = urljoin(base_url, href)
                            break
                    if link == base_url:
                        a_first = sib.find("a", href=True)
                        if a_first:
                            link = urljoin(base_url, a_first["href"])
                sib = sib.next_sibling
            venue = venue.replace("NeuIPS", "NeurIPS")
            full_title = f"{title} · {venue}" if venue else title
            m_yr = re.search(r'\b(202\d)\b', venue)
            pub_year = m_yr.group(1) if m_yr else "2026"
            m_ar = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{2})(\d{2})\.', link)
            if m_ar:
                pub_date = f"20{m_ar.group(1)}-{m_ar.group(2)}"
                dt = datetime(int("20" + m_ar.group(1)), int(m_ar.group(2)), 1, tzinfo=timezone.utc)
                ts = dt.timestamp()
            else:
                pub_date = pub_year
                ts = datetime(int(pub_year), 1, 1, tzinfo=timezone.utc).timestamp()
            entries.append({"title": full_title, "link": link, "published": pub_date, "timestamp": ts})
        if entries:
            return entries[:10]

    # 17. Wai-Chung Kwan (关伟聪) - #selected-publications ~ p
    if "kwanwaichung" in base_url or "Wai-Chung Kwan" in name or "关伟聪" in name:
        pub_h1 = soup.find(id="selected-publications")
        if pub_h1:
            sib = pub_h1.next_sibling
            while sib and getattr(sib, "name", None) != "h1":
                if getattr(sib, "name", None) == "p":
                    a_first = sib.find("a", href=True)
                    if a_first:
                        title = clean_text(a_first.get_text())
                        link = urljoin(base_url, a_first["href"])
                        txt = clean_text(sib.get_text())
                        m_v = re.search(r'\b(NeurIPS|ICML|ICLR|ACL|EMNLP|COLING|SIGDIAL|Preprint|Machine Intelligence Research)\b[^\.\[\(]*?(?:\(?\d{4}\)?|\d{4})', txt, re.IGNORECASE)
                        venue = m_v.group(0).strip(" .").replace("(", "").replace(")", "").strip() if m_v else ""
                        m_yr = re.search(r'\b(202\d)\b', txt)
                        pub_year = m_yr.group(1) if m_yr else "2026"
                        full = f"{title} · {venue}" if venue else title
                        m_ar = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{2})(\d{2})\.', link)
                        if m_ar:
                            pub_date = f"20{m_ar.group(1)}-{m_ar.group(2)}"
                            dt = datetime(int("20" + m_ar.group(1)), int(m_ar.group(2)), 1, tzinfo=timezone.utc)
                            ts = dt.timestamp()
                        else:
                            pub_date = pub_year
                            ts = datetime(int(pub_year), 1, 1, tzinfo=timezone.utc).timestamp()
                        entries.append({"title": full, "link": link, "published": pub_date, "timestamp": ts})
                sib = sib.next_sibling
        if entries:
            return entries[:10]

    # 18. Yixuan Tang (汤亦轩) - publications.json
    if "yixuantt" in base_url or "Yixuan Tang" in name or "汤亦轩" in name:
        try:
            import requests as _requests
            p_url = urljoin(base_url, "publications.json")
            r = _requests.get(p_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
            if r.status_code == 200:
                pubs = r.json()
                for p in pubs:
                    title = clean_text(p.get("title", ""))
                    if not title:
                        continue
                    venue_raw = p.get("venue", "")
                    m_short = re.search(r'\(([^)]+)\)\s*(\d{4})', venue_raw)
                    if m_short:
                        venue = f"{m_short.group(1)} {m_short.group(2)}"
                    else:
                        m_v = re.search(r'\b(NeurIPS|ICML|ICLR|ACL|EMNLP|COLM|ICAIF)\b.*?(\d{4})', venue_raw)
                        venue = f"{m_v.group(1)} {m_v.group(2)}" if m_v else venue_raw
                    full_title = f"{title} · {venue}" if venue else title
                    link = p.get("url") or base_url
                    year = str(p.get("year") or "")
                    m_ar = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{2})(\d{2})\.', link)
                    if m_ar:
                        pub_date = f"20{m_ar.group(1)}-{m_ar.group(2)}"
                        dt = datetime(int("20" + m_ar.group(1)), int(m_ar.group(2)), 1, tzinfo=timezone.utc)
                        ts = dt.timestamp()
                    elif year:
                        pub_date = year
                        try:
                            ts = datetime(int(year), 1, 1, tzinfo=timezone.utc).timestamp()
                        except Exception:
                            ts = 0.0
                    else:
                        pub_date, ts = "", 0.0
                    entries.append({"title": full_title, "link": link, "published": pub_date, "timestamp": ts})
        except Exception:
            pass
        if entries:
            return entries[:10]

    # 19. Scale AI Research Blog (labs.scale.com)
    if "labs.scale.com" in base_url or "scale ai" in name.lower():
        seen = set()
        for a in soup.select("a[href^='/blog/']"):
            href = a.get("href", "")
            if not href or href in seen:
                continue
            h3 = a.find(["h3", "h2", "h4"])
            title = clean_text(h3.get_text()) if h3 else ""
            if not title or len(title) < 6:
                continue
            ds, ts = _parse_en_date(a.get_text(" ", strip=True))
            if not ds:
                continue
            seen.add(href)
            entries.append({"title": title, "link": urljoin(base_url, href), "published": ds, "timestamp": ts})
        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if entries:
            return entries[:10]

    # 20. OpenAI Alignment (alignment.openai.com)
    if "alignment.openai.com" in base_url or "openai alignment" in name.lower():
        seen = set()
        for a in soup.select("a[href*='/index/']"):
            href = a.get("href", "")
            if not href or href in seen or href == "/research/index/":
                continue
            t_el = a.find("time")
            ds, ts = _parse_en_date(t_el.get_text() if t_el else "")
            if not ds:
                continue
            title_el = a.select_one("span.text-h5, h2, h3, h4")
            if not title_el:
                for sp in a.find_all("span"):
                    cls = sp.get("class") or []
                    if "sr-only" not in cls and len(clean_text(sp.get_text())) > 8:
                        title_el = sp
                        break
            title = clean_text(title_el.get_text()) if title_el else ""
            if not title or len(title) < 6:
                continue
            seen.add(href)
            entries.append({"title": title, "link": urljoin(base_url, href), "published": ds, "timestamp": ts})
        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if entries:
            return entries[:10]

    # 21. Anthropic Research & Engineering (anthropic.com/research, anthropic.com/engineering)
    if "anthropic.com" in base_url or "anthropic" in name.lower():
        seen = set()
        # Listing dates live in a sibling header, and some headlines link
        # outside /research/. Prefer these rows over duplicate featured cards.
        for row in soup.select("article[data-listing-row]"):
            a = row.select_one("h2 a[href], h3 a[href], h4 a[href]")
            date = row.find("time")
            if not a or not date or a["href"] in seen:
                continue
            ds, ts = _parse_en_date(date.get_text(strip=True))
            title = clean_text(a.get_text(" ", strip=True))
            if not ds or not title:
                continue
            seen.add(a["href"])
            entries.append({"title": title, "link": urljoin(base_url, a["href"]), "published": ds, "timestamp": ts})

        for a in soup.select("a[href^='/research/']"):
            href = a.get("href", "")
            if not href or "/team/" in href or href in seen:
                continue
            p = a.parent
            t_el = a.find("time") or (p.find("time") if p else None)
            ds, ts = _parse_en_date(t_el.get_text() if t_el else "")
            if not ds:
                continue
            h_el = a.find(["h1", "h2", "h3", "h4", "span"]) or a
            title = clean_text(h_el.get_text())
            if not title or len(title) < 6:
                continue
            seen.add(href)
            entries.append({"title": title, "link": urljoin(base_url, href), "published": ds, "timestamp": ts})
        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if entries:
            return entries[:10]

    # 22. Qian Wang (persdre.github.io)
    if "persdre.github.io" in base_url or "qian wang" in name.lower():
        seen_titles = set()
        conf_months = {
            "aaai": 2,
            "iclr": 5,
            "cvpr": 6,
            "icml": 7,
            "acl": 8,
            "eccv": 9,
            "neurips": 9,
            "colm": 10,
            "emnlp": 11,
            "aacl": 11,
        }
        for card in soup.select("#pub-list .pub-card"):
            t_el = card.select_one(".pub-title")
            title = clean_text(t_el.get_text()) if t_el else ""
            if not title or len(title) < 8:
                continue
            key = title.lower()
            if key in seen_titles:
                continue
            seen_titles.add(key)

            v_el = card.select_one(".badge-venue")
            venue = clean_text(v_el.get_text()) if v_el else ""
            a_el = card.select_one(".pub-links a[href]")
            link = urljoin(base_url, a_el["href"]) if a_el and a_el.get("href") else base_url
            full_title = f"{title} · {venue}" if venue else title

            pub_date, ts = "", 0.0
            m_ar = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{2})(0[1-9]|1[0-2])\.', link)
            m_yr = re.search(r'\b(20[0-2]\d)\b', venue)
            if m_ar:
                y, m = 2000 + int(m_ar.group(1)), int(m_ar.group(2))
                pub_date = f"{y:04d}-{m:02d}"
                ts = datetime(y, m, 1, tzinfo=timezone.utc).timestamp()
            elif m_yr:
                yr = int(m_yr.group(1))
                v_low = venue.lower()
                m_num = next((m for c, m in conf_months.items() if c in v_low), None)
                if m_num:
                    pub_date = f"{yr:04d}-{m_num:02d}"
                    ts = datetime(yr, m_num, 1, tzinfo=timezone.utc).timestamp()
                else:
                    pub_date = f"{yr:04d}"
                    ts = datetime(yr, 1, 1, tzinfo=timezone.utc).timestamp()

            entries.append({"title": full_title, "link": link, "published": pub_date, "timestamp": ts})

        entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if entries:
            return entries[:10]

    return entries
