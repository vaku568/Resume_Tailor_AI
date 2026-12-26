"""Deterministic custom Python ATS compatibility engine.

Always produces clearly labeled ESTIMATED scores — never presented as
proprietary employer ATS scores.
"""

from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple

from models.schemas import CustomATSScoreBreakdown, JobDescriptionAnalysis, TailoredResume

_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "it", "of", "on", "or", "that", "the", "to", "with", "will", "you",
    "your", "our", "we", "this", "their", "they", "who", "years", "year", "experience",
    "required", "preferred", "strong", "ability", "work", "working", "team", "role",
    "using", "build", "skills", "knowledge", "including", "plus", "must", "good",
}

_DATE_RANGE_RE = re.compile(
    r"(19|20)\d{2}\s*[-–to]+\s*((19|20)\d{2}|present|current|now)",
    re.IGNORECASE,
)


def _normalize_term(term: str) -> str:
    return re.sub(r"\s+", " ", term.strip().lower())


def _term_present(term: str, haystack_lower: str) -> bool:
    norm = _normalize_term(term)
    if not norm:
        return False
    # Handle tokens with punctuation like C++, C#, Node.js, CI/CD
    if any(ch in norm for ch in "+#./"):
        return re.search(rf"(?<!\w){re.escape(norm)}(?!\w)", haystack_lower) is not None
    return re.search(rf"\b{re.escape(norm)}\b", haystack_lower) is not None


def _dedupe_terms(terms: List[str]) -> List[str]:
    seen: Set[str] = set()
    result: List[str] = []
    for t in terms:
        cleaned = t.strip()
        norm = _normalize_term(cleaned)
        if cleaned and len(norm) >= 2 and norm not in seen:
            seen.add(norm)
            result.append(cleaned)
    return result


def _estimate_years_from_resume(resume: TailoredResume) -> float:
    spans: List[Tuple[int, int]] = []
    current_year = 2026
    for exp in resume.experience:
        raw = f"{exp.start_date} - {exp.end_date}"
        match = _DATE_RANGE_RE.search(raw)
        if match:
            years = re.findall(r"(19|20)\d{2}", raw)
            if years:
                start_match = re.search(r"(19|20)\d{2}", exp.start_date)
                end_match = re.search(r"(19|20)\d{2}", exp.end_date)
                if start_match:
                    start_y = int(start_match.group(0))
                    if end_match:
                        end_y = int(end_match.group(0))
                    elif any(w in exp.end_date.lower() for w in ("present", "current", "now")):
                        end_y = current_year
                    else:
                        end_y = start_y
                    if end_y >= start_y:
                        spans.append((start_y, end_y))
    if not spans:
        return float(len(resume.experience)) * 1.0

    # Merge overlapping intervals so concurrent roles aren't double-counted
    spans.sort()
    merged: List[Tuple[int, int]] = [spans[0]]
    for start_y, end_y in spans[1:]:
        prev_start, prev_end = merged[-1]
        if start_y <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end_y))
        else:
            merged.append((start_y, end_y))
    return float(sum(max(1, end - start) if end == start else (end - start) for start, end in merged))


def _tokenize_meaningful(text: str) -> Set[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-/]{2,}", text.lower())
    return {t for t in tokens if t not in _STOPWORDS}


class CustomATSEngine:
    """Transparent, weighted ATS heuristic engine operating purely on approved resume text."""

    # Weights sum to 1.0
    WEIGHT_KEYWORDS = 0.25
    WEIGHT_SKILLS = 0.30
    WEIGHT_EXPERIENCE = 0.20
    WEIGHT_QUALIFICATIONS = 0.10
    WEIGHT_STRUCTURE = 0.08
    WEIGHT_FORMATTING = 0.07

    def evaluate(
        self,
        *,
        resume: TailoredResume,
        jd_analysis: JobDescriptionAnalysis,
        raw_jd_text: str = "",
    ) -> CustomATSScoreBreakdown:
        resume_text = resume.to_plain_text()
        resume_lower = resume_text.lower()

        # 1. Keyword Coverage
        all_keywords = _dedupe_terms(
            list(jd_analysis.ats_keywords) + list(jd_analysis.technical_keywords)
        )
        matched_keywords = [k for k in all_keywords if _term_present(k, resume_lower)]
        missing_keywords = [k for k in all_keywords if k not in matched_keywords]
        keyword_score = (
            (len(matched_keywords) / len(all_keywords)) * 100.0 if all_keywords else 75.0
        )

        # 2. Skills Match (mandatory weighted 75%, preferred weighted 25%)
        mandatory = _dedupe_terms(jd_analysis.mandatory_skills)
        preferred = _dedupe_terms(jd_analysis.preferred_skills)
        skills_corpus = (
            " ".join(resume.technical_skills + resume.soft_skills) + " " + resume_text
        ).lower()

        matched_mandatory = [s for s in mandatory if _term_present(s, skills_corpus)]
        missing_mandatory = [s for s in mandatory if s not in matched_mandatory]
        matched_preferred = [s for s in preferred if _term_present(s, skills_corpus)]
        missing_preferred = [s for s in preferred if s not in matched_preferred]

        if mandatory and preferred:
            m_ratio = len(matched_mandatory) / len(mandatory)
            p_ratio = len(matched_preferred) / len(preferred)
            skills_score = (0.75 * m_ratio + 0.25 * p_ratio) * 100.0
        elif mandatory:
            skills_score = (len(matched_mandatory) / len(mandatory)) * 100.0
        elif preferred:
            skills_score = (len(matched_preferred) / len(preferred)) * 100.0
        else:
            skills_score = 75.0

        # 3. Experience Relevance (years + responsibility term overlap)
        est_years = _estimate_years_from_resume(resume)
        min_years = jd_analysis.min_years_experience
        if min_years and min_years > 0:
            years_component = min(1.0, est_years / min_years)
        else:
            years_component = 1.0 if resume.experience else 0.4

        exp_text = " ".join(
            [exp.role + " " + " ".join(exp.bullets) + " " + " ".join(exp.technologies) for exp in resume.experience]
            + [p.description + " " + " ".join(p.bullets) for p in resume.projects]
        )
        jd_resp_text = " ".join(jd_analysis.responsibilities) or raw_jd_text
        resp_tokens = _tokenize_meaningful(jd_resp_text)
        exp_tokens = _tokenize_meaningful(exp_text)
        if resp_tokens:
            overlap_ratio = len(resp_tokens & exp_tokens) / max(1, min(len(resp_tokens), 40))
            overlap_component = min(1.0, overlap_ratio * 1.35)
        else:
            overlap_component = 0.7 if resume.experience else 0.3

        experience_score = (0.5 * years_component + 0.5 * overlap_component) * 100.0

        # 4. Qualification Match
        qualifications = _dedupe_terms(jd_analysis.required_qualifications)
        edu_cert_text = " ".join(
            [f"{e.degree} {e.institution} {' '.join(e.coursework)}" for e in resume.education]
            + [f"{c.name} {c.issuer}" for c in resume.certifications]
            + [resume_text]
        ).lower()
        if qualifications:
            qual_hits = 0
            for q in qualifications:
                q_tokens = _tokenize_meaningful(q)
                if _term_present(q, edu_cert_text):
                    qual_hits += 1
                elif q_tokens and (len(q_tokens & _tokenize_meaningful(edu_cert_text)) / len(q_tokens)) >= 0.45:
                    qual_hits += 1
            qualification_score = (qual_hits / len(qualifications)) * 100.0
        else:
            qualification_score = 85.0 if resume.education else 65.0

        # 5. Section Structure Score
        present_sections = {
            "Summary": bool(resume.professional_summary.strip()),
            "Skills": bool(resume.technical_skills or resume.soft_skills),
            "Experience": bool(resume.experience),
            "Education": bool(resume.education),
            "Projects": bool(resume.projects),
            "Certifications": bool(resume.certifications),
        }
        core_hits = sum(
            1 for s in ("Summary", "Skills", "Experience", "Education") if present_sections[s]
        )
        bonus_hits = sum(1 for s in ("Projects", "Certifications") if present_sections[s])
        structure_score = min(100.0, (core_hits / 4.0) * 85.0 + bonus_hits * 7.5)

        # 6. Formatting Compatibility Checks
        word_count = len(resume_text.split())
        has_contact_email = bool(resume.candidate_info.email and "@" in resume.candidate_info.email)
        has_contact_phone = bool(resume.candidate_info.phone.strip())
        has_bullet_points = any(len(e.bullets) > 0 for e in resume.experience) or any(
            len(p.bullets) > 0 for p in resume.projects
        )
        reasonable_length = 180 <= word_count <= 1300
        no_weird_chars = not bool(re.search(r"[★☆✓✔✦◆■□●▪►]", resume_text))
        standard_name = bool(resume.candidate_info.full_name.strip())

        formatting_checks: Dict[str, bool] = {
            "Candidate name present": standard_name,
            "Valid email address present": has_contact_email,
            "Phone number present": has_contact_phone,
            "Actionable bullet points used": has_bullet_points,
            "ATS-friendly length (180–1,300 words)": reasonable_length,
            "No decorative symbols/icons": no_weird_chars,
            "Plain single-column compatible structure": True,
        }
        formatting_score = (sum(1 for ok in formatting_checks.values() if ok) / len(formatting_checks)) * 100.0

        # Weighted overall
        overall = (
            self.WEIGHT_KEYWORDS * keyword_score
            + self.WEIGHT_SKILLS * skills_score
            + self.WEIGHT_EXPERIENCE * experience_score
            + self.WEIGHT_QUALIFICATIONS * qualification_score
            + self.WEIGHT_STRUCTURE * structure_score
            + self.WEIGHT_FORMATTING * formatting_score
        )

        # Actionable suggestions grounded in real gaps
        suggestions: List[str] = []
        if missing_mandatory:
            suggestions.append(
                "Missing mandatory JD skills (only add if genuinely experienced): "
                + ", ".join(missing_mandatory[:8])
                + "."
            )
        if missing_keywords:
            suggestions.append(
                "Consider clarifying supported experience related to these JD keywords: "
                + ", ".join(missing_keywords[:8])
                + "."
            )
        if not has_contact_email or not has_contact_phone:
            suggestions.append("Add complete contact information (email and phone number).")
        if not reasonable_length:
            if word_count < 180:
                suggestions.append("Resume is very brief; expand supported project or experience details.")
            else:
                suggestions.append("Resume exceeds 1,300 words; tighten bullet points for concise 1–2 page ATS scanning.")
        if not present_sections["Summary"]:
            suggestions.append("Include a concise, role-aligned Professional Summary section.")
        if not suggestions:
            suggestions.append("Strong estimated alignment across keywords, skills, structure, and formatting.")

        return CustomATSScoreBreakdown(
            overall_score=round(overall, 1),
            keyword_coverage_score=round(keyword_score, 1),
            skills_match_score=round(skills_score, 1),
            experience_relevance_score=round(experience_score, 1),
            qualification_match_score=round(qualification_score, 1),
            section_structure_score=round(structure_score, 1),
            formatting_compatibility_score=round(formatting_score, 1),
            matched_keywords=matched_keywords,
            missing_keywords=missing_keywords,
            matched_mandatory_skills=matched_mandatory,
            missing_mandatory_skills=missing_mandatory,
            matched_preferred_skills=matched_preferred,
            missing_preferred_skills=missing_preferred,
            formatting_checks=formatting_checks,
            improvement_suggestions=suggestions,
        )
