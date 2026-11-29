"""Resume parser using NLP (spaCy).

SETUP
    pip install -r requirements.txt
    python -m spacy download en_core_web_sm

USAGE
    python parse_resume.py sample_resume.txt
    python parse_resume.py resume.pdf --out result.json
    python parse_resume.py resume.docx --match job_description.txt
    python parse_resume.py ./resumes --match job.txt --csv ranking.csv   # a whole folder

What it extracts: name, email, phone, LinkedIn/GitHub, skills, education,
job titles, companies, and estimated years of experience. With --match it also
scores the resume against a job description by skill overlap.

How: spaCy's named-entity recogniser finds the person and organisations,
a PhraseMatcher finds skills, and regular expressions handle contact details,
degrees and date ranges. Section headings split the document into parts.
It is a rule-based starting point; real resumes vary a lot, so expect to tune it.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

import spacy
from spacy.matcher import PhraseMatcher

# ---------- Skills dictionary: display name -> alternative spellings ----------
SKILLS = {
    "Python": [], "Java": [], "JavaScript": ["js"], "TypeScript": [], "C++": [], "C#": [],
    "Go": ["golang"], "Rust": [], "Kotlin": [], "Swift": [], "C": [], "PHP": [], "Ruby": [],
    "SQL": [], "MySQL": [], "PostgreSQL": ["postgres"], "MongoDB": [], "Redis": [], "SQLite": [],
    "HTML": [], "CSS": [], "React": ["reactjs", "react.js"], "Angular": [], "Vue": ["vue.js"],
    "Node.js": ["nodejs"], "Express": ["express.js"], "Django": [], "Flask": [], "FastAPI": [],
    "Spring Boot": [], "Pandas": [], "NumPy": [], "scikit-learn": ["sklearn", "scikit learn"],
    "TensorFlow": [], "PyTorch": [], "Keras": [], "spaCy": [], "NLTK": [], "OpenCV": [],
    "NLP": ["natural language processing"], "Machine Learning": [], "Deep Learning": [],
    "Computer Vision": [], "Data Analysis": [], "Data Visualization": [],
    "Tableau": [], "Power BI": [], "Excel": [], "Matplotlib": [],
    "AWS": ["amazon web services"], "Azure": [], "GCP": ["google cloud"],
    "Docker": [], "Kubernetes": ["k8s"], "Git": [], "GitHub": [], "Linux": [],
    "CI/CD": [], "Jenkins": [], "Terraform": [], "REST API": ["rest apis", "restful"],
    "GraphQL": [], "Microservices": [], "Agile": [], "Scrum": [], "Jira": [],
    "Spark": ["pyspark"], "Hadoop": [], "Kafka": [], "Airflow": [], "ETL": [],
    "Android": [], "Flutter": [], "React Native": [], "Figma": [],
    "Selenium": [], "Pytest": [], "JUnit": [], "Notion": [],
}
SKILL_NAMES = {name.lower() for name in SKILLS} | {a for al in SKILLS.values() for a in al}
# Short names that are also ordinary words or letters must match case exactly.
CASE_SENSITIVE = {"C", "Go", "Swift"}

SECTIONS = {
    "summary": r"summary|professional summary|profile|objective|career objective|about me",
    "experience": r"(?:work |professional |employment )?experience|employment(?: history)?|work history|career history",
    "education": r"education|academics?|academic (?:background|qualifications)|qualifications",
    "skills": r"(?:technical |key |core )?skills|technologies|tech stack|competencies",
    "projects": r"(?:personal |academic )?projects",
    "certifications": r"certifications?|licenses|courses|training",
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+?\d[\d ().-]{8,}\d")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+", re.I)
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
DEGREE_RE = re.compile(
    r"\b(?:Ph\.?D\.?|Doctorate|MBA|M\.?\s?Tech|M\.?\s?Sc\.?|MCA|MS|ME|MA|"
    r"Master(?:'s)?(?: of [A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)*)?|"
    r"B\.?\s?Tech|B\.?\s?Sc\.?|BCA|BE|BA|BS|"
    r"Bachelor(?:'s)?(?: of [A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)*)?|Diploma)\b"
)
INSTITUTION_RE = re.compile(r"University|College|Institute|School|Academy|IIT|NIT", re.I)
TITLE_RE = re.compile(
    r"\b(Engineer|Developer|Analyst|Manager|Intern|Scientist|Designer|Consultant|"
    r"Architect|Lead|Administrator|Specialist|Programmer)\b", re.I)

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE = rf"(?:{_MONTH}\.?,?\s+)?(?:19|20)\d{{2}}"
RANGE_RE = re.compile(rf"({_DATE})\s*(?:-|–|—|to)\s*({_DATE}|Present|Current|Now|Till date)", re.I)


# ---------- 1. Read the file ----------
def read_text(path):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    elif suffix == ".docx":
        import docx
        document = docx.Document(path)
        lines = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                lines += [cell.text for cell in row.cells]
        text = "\n".join(lines)
    elif suffix in (".txt", ".md"):
        text = path.read_text(encoding="utf-8", errors="ignore")
    else:
        raise ValueError(f"Unsupported file type: {suffix} (use PDF, DOCX or TXT)")
    return clean(text)


def clean(text):
    text = text.replace("\u00a0", " ").replace("\t", " ")
    text = re.sub(r"[•▪●◦■]", "-", text)
    text = re.sub(r" {2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------- 2. Split into sections ----------
def heading_of(line):
    candidate = line.strip().rstrip(":").strip()
    if not candidate or len(candidate.split()) > 4:
        return None
    for label, pattern in SECTIONS.items():
        if re.fullmatch(pattern, candidate, re.I):
            return label
    return None


def split_sections(text):
    sections, current = {"header": []}, "header"
    for line in text.splitlines():
        label = heading_of(line)
        if label:
            current = label
            sections.setdefault(current, [])
        else:
            sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


# ---------- 3. Extractors ----------
def find_name(text, nlp):
    lines = [l.strip() for l in text.splitlines() if l.strip()][:8]
    for line in lines:                       # NLP: look for a PERSON entity
        for ent in nlp(line).ents:
            if ent.label_ == "PERSON" and len(ent.text.split()) >= 2:
                return ent.text
    for line in lines[:5]:                   # fallback: a short, name-shaped line
        words = line.split()
        if (2 <= len(words) <= 4 and all(re.fullmatch(r"[A-Za-z.'-]+", w) for w in words)
                and not TITLE_RE.search(line) and not re.search(r"resume|curriculum|vitae", line, re.I)):
            return line.title() if line.isupper() else line
    return None


def first_match(regex, text):
    m = regex.search(text)
    return m.group() if m else None


def find_phone(text):
    for m in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 10 <= len(digits) <= 13:
            return m.group().strip()
    return None


def build_skill_matchers(nlp):
    lower, exact = PhraseMatcher(nlp.vocab, attr="LOWER"), PhraseMatcher(nlp.vocab, attr="ORTH")
    for name, aliases in SKILLS.items():
        if name in CASE_SENSITIVE:
            exact.add(name, [nlp.make_doc(name)])
            if aliases:
                lower.add(name, [nlp.make_doc(a) for a in aliases])
        else:
            lower.add(name, [nlp.make_doc(a) for a in [name] + aliases])
    return lower, exact


def find_skills(text, nlp, matchers):
    doc = nlp(text)
    found = set()
    for matcher in matchers:
        for match_id, _, _ in matcher(doc):
            found.add(nlp.vocab.strings[match_id])
    return sorted(found, key=str.lower)


SPLIT_RE = re.compile(r"\s+[-–—|]\s+|\s*\|\s*")  # separators like " - " or "|"


def parse_education(text, nlp):
    entries, current = [], {}

    def flush():
        nonlocal current
        if current.get("degree") or current.get("institution"):
            entries.append(current)
        current = {}

    for raw in text.splitlines():
        line = raw.strip(" -")
        if not line:
            flush()
            continue
        parts = [p.strip() for p in SPLIT_RE.split(line) if p.strip()]
        degree_part = next((p for p in parts if DEGREE_RE.search(p)), None)
        if degree_part and current.get("degree"):   # a second degree starts a new entry
            flush()
        if degree_part and "degree" not in current:
            current["degree"] = re.sub(r"\s*[(,].*$", "", degree_part).strip()
        if "institution" not in current:
            inst = next((p for p in parts if INSTITUTION_RE.search(p)), None)
            if not inst and not degree_part:        # no keyword: ask the NER model
                orgs = [e.text for e in nlp(line).ents if e.label_ == "ORG"]
                inst = orgs[0] if orgs else None
            if inst:
                current["institution"] = re.sub(r"\s*\(.*$", "", inst).strip()
        elif INSTITUTION_RE.search(line) and not degree_part and current.get("institution"):
            flush()   # a second institution means a new entry (PDFs lose blank lines)
            current["institution"] = re.sub(r"\s*\(.*$", "", next(p for p in parts if INSTITUTION_RE.search(p))).strip()
        years = YEAR_RE.findall(line)
        if years:
            current.setdefault("years", []).extend(years)
        gpa = re.search(r"(?:CGPA|GPA)\s*[:\-]?\s*(\d+(?:\.\d+)?)", line, re.I)
        if gpa:
            current["gpa"] = gpa.group(1)
    flush()
    return entries


def to_month_index(token, is_end):
    token = token.strip().lower().rstrip(".,")
    if token in ("present", "current", "now", "till date"):
        today = date.today()
        return today.year * 12 + today.month
    year = int(YEAR_RE.search(token).group())
    month_match = re.match(r"[a-z]{3}", token)
    month = MONTHS.get(month_match.group()) if month_match else None
    return year * 12 + (month or (12 if is_end else 1))


def estimate_experience(text):
    """Add up the date ranges, merging overlaps so parallel jobs aren't double counted."""
    spans = []
    for start, end in RANGE_RE.findall(text):
        a, b = to_month_index(start, False), to_month_index(end, True)
        if b >= a:
            spans.append((a, b))
    spans.sort()
    total, current_end = 0, None
    for a, b in spans:
        if current_end is None or a > current_end:
            total += b - a + 1
            current_end = b
        elif b > current_end:
            total += b - current_end
            current_end = b
    return round(total / 12, 1)


def find_titles_and_companies(text, nlp):
    titles, companies = [], []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("-") or len(line.split()) > 12 or not TITLE_RE.search(line):
            continue
        parts = re.split(r"\s+[-–—|@]\s+|\s+at\s+|\s*\|\s*", line)
        if parts[0] not in titles:
            titles.append(parts[0].strip())
        if len(parts) > 1:  # drop a trailing ", City" but keep "Inc."/"Ltd"
            company = re.sub(r",\s*(?!Inc|Ltd|LLC|Pvt|Corp)[A-Z][\w .]*$", "", parts[1]).strip()
            if company and company not in companies:
                companies.append(company)
    if not companies:   # fall back to the NER model's ORG entities
        for ent in nlp(text).ents:
            if (ent.label_ == "ORG" and len(ent.text) > 2 and ent.text not in companies
                    and ent.text.lower() not in SKILL_NAMES):
                companies.append(ent.text)
    return titles[:8], companies[:8]


# ---------- 4. Put it together ----------
def parse_resume(text, nlp, matchers):
    sections = split_sections(text)
    work_text = sections.get("experience") or "\n".join(
        v for k, v in sections.items() if k not in ("education", "projects", "certifications"))
    titles, companies = find_titles_and_companies(work_text, nlp)
    stated = re.search(r"(\d{1,2})\+?\s*(?:years|yrs)", sections.get("summary", ""), re.I)
    return {
        "name": find_name(text, nlp),
        "email": first_match(EMAIL_RE, text),
        "phone": find_phone(text),
        "linkedin": first_match(LINKEDIN_RE, text),
        "github": first_match(GITHUB_RE, text),
        "skills": find_skills(text, nlp, matchers),
        "education": parse_education(sections.get("education", ""), nlp),
        "job_titles": titles,
        "companies": companies,
        "years_experience_estimate": estimate_experience(work_text),
        "years_experience_stated": int(stated.group(1)) if stated else None,
        "sections_found": [s for s in sections if s != "header" and sections[s]],
    }


def match_job(result, job_text, nlp, matchers):
    wanted = find_skills(job_text, nlp, matchers)
    have = set(result["skills"])
    matched = [s for s in wanted if s in have]
    return {
        "required_skills_found_in_job": wanted,
        "matched": matched,
        "missing": [s for s in wanted if s not in have],
        "score_percent": round(100 * len(matched) / len(wanted)) if wanted else None,
    }


def collect_files(inputs):
    files = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in (".pdf", ".docx", ".txt"))
        elif p.is_file():
            files.append(p)
        else:
            sys.exit(f"Not found: {item}")
    if not files:
        sys.exit("No resume files found.")
    return files


def main():
    ap = argparse.ArgumentParser(description="Parse resumes with NLP.")
    ap.add_argument("inputs", nargs="+", help="resume file(s) (PDF/DOCX/TXT) or a folder")
    ap.add_argument("--match", help="job description text file to score against")
    ap.add_argument("--out", help="save the full results as JSON")
    ap.add_argument("--csv", help="save a one-row-per-resume summary as CSV")
    args = ap.parse_args()

    try:
        nlp = spacy.load("en_core_web_sm")
    except OSError:
        sys.exit("Missing language model. Run:  python -m spacy download en_core_web_sm")
    matchers = build_skill_matchers(nlp)
    job_text = Path(args.match).read_text(encoding="utf-8", errors="ignore") if args.match else None

    results = []
    for path in collect_files(args.inputs):
        try:
            result = parse_resume(read_text(path), nlp, matchers)
        except Exception as err:  # one bad file shouldn't stop a batch
            print(f"Skipped {path.name}: {err}", file=sys.stderr)
            continue
        result["file"] = path.name
        if job_text:
            result["job_match"] = match_job(result, job_text, nlp, matchers)
        results.append(result)

    if not results:
        sys.exit("No resumes could be parsed.")
    if job_text:
        results.sort(key=lambda r: r["job_match"]["score_percent"] or 0, reverse=True)
    print(json.dumps(results[0] if len(results) == 1 else results, indent=2, ensure_ascii=False))

    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved {args.out}", file=sys.stderr)
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "name", "email", "phone", "years_experience", "skills", "match_percent"])
            for r in results:
                w.writerow([r["file"], r["name"], r["email"], r["phone"], r["years_experience_estimate"],
                            "; ".join(r["skills"]), (r.get("job_match") or {}).get("score_percent", "")])
        print(f"Saved {args.csv}", file=sys.stderr)


if __name__ == "__main__":
    main()
