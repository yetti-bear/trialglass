"""Real-data Phase II/III/IV RCT corpus manifest ("The Modern COMPare 10,000").

Zero mock data:
- Preserves all 28 curated landmark Phase III/IV RCTs (30 linked full-text JATS XML papers), including Oxford COMPare
  historical ground-truth trials (Goldacre et al., Trials 2019; 20:118, PMC6375128), documented pre-unblinding SAP
  amendments (T2: NCT04280705 ACTT-1), and multi-paper split reporting (T3: NCT01206062 SPRINT across 3 papers).
- Automatically merges the auto-discovered >=10,000-RCT completed interventional corpus from
  `trialglass/data_corpus/modern_compare_10000_manifest.json` (with fallback to legacy manifests).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class LinkedPublicationSeed:
    pmid: str
    pmcid: str
    paper_scope: str  # "PRIMARY" or "SECONDARY_SUBSTUDY"
    scope_note: str = ""
    text_tier: str = "FULLTEXT_PMC_JATS_XML"  # "FULLTEXT_PMC_JATS_XML" or "PUBMED_STRUCTURED_ABSTRACT"


@dataclass(frozen=True)
class TrialCohortEntry:
    nct_id: str
    cohort_source: str  # "OXFORD_COMPARE" or "CTTI_AACT"
    drug_aliases: List[str]
    condition_plain: str
    publications: List[LinkedPublicationSeed]
    compare_sheet_id: Optional[str] = None
    historical_archive_url: Optional[str] = None
    documented_v_baseline_measure: Optional[str] = None
    documented_v_baseline_time_frame: Optional[str] = None
    documented_v_baseline_date: Optional[str] = None
    documented_amendment_date: Optional[str] = None
    documented_pre_unblinding_sap: bool = False
    documented_sap_citation: Optional[str] = None


CURATED_28_COHORT: List[TrialCohortEntry] = [
    # --- Group A: 12 Real Oxford COMPare Project RCTs with Full-Text PMC JATS XML & Posted SAEs ---
    TrialCohortEntry(
        nct_id="NCT01206062",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["SPRINT", "intensive blood pressure", "antihypertensive", "chlorthalidone", "amlodipine"],
        condition_plain="high blood pressure cardiovascular risk",
        compare_sheet_id="1c-i-kg9X1xA12DDCT_rjqYX8BOugcJj9T5hMNxN9Qt4",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/record/NCT01206062",
        publications=[
            LinkedPublicationSeed("26551272", "PMC4689591", "PRIMARY", "Primary SPRINT cardiovascular composite trial report (NEJM)"),
            LinkedPublicationSeed("42614618", "PMC13482511", "SECONDARY_SUBSTUDY", "SPRINT brain small-vessel MRI secondary sub-study"),
            LinkedPublicationSeed("41965144", "PMC13092039", "SECONDARY_SUBSTUDY", "SPRINT secondary biomarker/sub-group analysis"),
        ],
    ),
    TrialCohortEntry(
        nct_id="NCT01673867",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["nivolumab", "Opdivo", "BMS-936558", "docetaxel", "CheckMate 057"],
        condition_plain="advanced nonsquamous non-small-cell lung cancer",
        compare_sheet_id="148aDkt-JstDnGBhqNdTZp8fPWCkRbLRsi4BRqlbu76g",
        historical_archive_url="https://clinicaltrials.gov/archive/NCT01673867/2012_10_24",
        publications=[LinkedPublicationSeed("26412456", "PMC5705936", "PRIMARY", "CheckMate 057 primary trial report (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01668784",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["nivolumab", "Opdivo", "everolimus", "Afinitor", "CheckMate 025"],
        condition_plain="advanced renal-cell kidney cancer",
        compare_sheet_id="1P2zM4DRXAmWl_RLJs5PpxsTe2CkWSqE1vdPPNnmEWco",
        historical_archive_url="https://clinicaltrials.gov/show/NCT01668784",
        publications=[LinkedPublicationSeed("26406148", "PMC5719487", "PRIMARY", "CheckMate 025 primary trial report (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01865747",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["cabozantinib", "Cabometyx", "XL184", "everolimus", "METEOR"],
        condition_plain="advanced renal-cell kidney cancer",
        compare_sheet_id="1TCRUUZO5jSm0IVEklPkNPjKkYkDMUtp47j7C0NUxPBE",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/NCT01865747",
        publications=[LinkedPublicationSeed("26406150", "PMC5024539", "PRIMARY", "METEOR cabozantinib primary report (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT00807040",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["mitral valve repair", "mitral valve replacement", "CTSN"],
        condition_plain="severe ischemic mitral regurgitation",
        compare_sheet_id="1tunIl7eAGKvQinPtzHeP8CiwU9GglkH0seUnPN1cHe8",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/NCT00807040",
        publications=[LinkedPublicationSeed("26550689", "PMC4908819", "PRIMARY", "CTSN 2-year mitral regurgitation outcomes (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01346189",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["statin adherence", "LDL cholesterol incentives", "atorvastatin"],
        condition_plain="elevated LDL cholesterol cardiovascular risk",
        compare_sheet_id="1FziN7-JYsDe7ahysg6Z4RnXIyNhd8PMqCsYy94StHtU",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/NCT01346189",
        publications=[LinkedPublicationSeed("26547464", "PMC5509443", "PRIMARY", "Financial incentives for LDL lipid control (JAMA)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01146873",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["efavirenz", "Sustiva", "lopinavir", "ritonavir", "Kaletra"],
        condition_plain="pediatric HIV infection",
        compare_sheet_id="1Gfjvk5iTwWTI7WIt-_-Fl37V5PjpukTxNPVUCzpXISs",
        historical_archive_url="https://clinicaltrials.gov/show/NCT01146873",
        publications=[LinkedPublicationSeed("26529159", "PMC4655876", "PRIMARY", "Pediatric efavirenz switch trial (JAMA)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01272635",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["azithromycin", "Zithromax", "APRIL"],
        condition_plain="preschool severe lower respiratory tract illness",
        compare_sheet_id="1sS5CEggFn41gaUErP6ErIX0UVdXVOyFz5VVE-caHlFg",
        historical_archive_url="https://clinicaltrials.gov/show/NCT01272635",
        publications=[LinkedPublicationSeed("26575060", "PMC4757487", "PRIMARY", "APRIL early azithromycin preschool trial (JAMA)")],
    ),
    TrialCohortEntry(
        nct_id="NCT02053493",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["isosorbide mononitrate", "Imdur", "NEAT-HFpEF"],
        condition_plain="heart failure with preserved ejection fraction",
        compare_sheet_id="1jCwJbak-f-nG4YQpCghJVVLJxU2Wdi2T0PtOys58iag",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/record/NCT02053493",
        publications=[LinkedPublicationSeed("26549714", "PMC4712067", "PRIMARY", "NEAT-HFpEF isosorbide mononitrate trial (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT00756600",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["sevoflurane", "general anesthesia", "bupivacaine", "GAS trial"],
        condition_plain="infant surgery neurodevelopmental safety",
        compare_sheet_id="1Dbt4whQhiBNHQx4s1CWhBCS3_Jlp1t1yXJJBDXxbf78",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/NCT00756600",
        publications=[LinkedPublicationSeed("26507180", "PMC5023520", "PRIMARY", "GAS 2-year neurodevelopmental outcome trial (Lancet)")],
    ),
    TrialCohortEntry(
        nct_id="NCT01372748",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["CPR chest compressions", "ROC CCC"],
        condition_plain="out-of-hospital cardiac arrest",
        compare_sheet_id="1fsuathdpHeOBXEUlVR8L6hIz1QMaeuKFj9LCkWIaHq4",
        historical_archive_url="https://clinicaltrials.gov/ct2/show/NCT01372748",
        publications=[LinkedPublicationSeed("25728722", "PMC4363111", "PRIMARY", "ROC continuous vs interrupted chest compressions report")],
    ),
    TrialCohortEntry(
        nct_id="NCT01489189",
        cohort_source="OXFORD_COMPARE_DEV_SET",
        drug_aliases=["ranibizumab", "Lucentis", "panretinal photocoagulation", "DRCR Protocol S"],
        condition_plain="proliferative diabetic retinopathy",
        compare_sheet_id="1guirfvsEo-p5s4paPc4a2H9N4vnZmg_jAty4k3HRSWs",
        historical_archive_url="https://clinicaltrials.gov/show/NCT01489189",
        publications=[LinkedPublicationSeed("27523491", "PMC5215763", "PRIMARY", "DRCR.net Protocol S ranibizumab trial (JAMA)")],
    ),

    # --- Group B: 16 Landmark Phase III/IV RCTs w/ CTTI AACT Longitudinal History & Posted SAEs ---
    TrialCohortEntry(
        nct_id="NCT04280705",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["remdesivir", "Veklury", "GS-5734", "ACTT-1"],
        condition_plain="hospitalized COVID-19 lower respiratory infection",
        documented_v_baseline_measure="Percentage of subjects reporting each severity rating on an 8-point ordinal scale",
        documented_v_baseline_time_frame="Day 15",
        documented_v_baseline_date="2020-02-21",
        documented_amendment_date="2020-04-02",
        documented_pre_unblinding_sap=True,
        documented_sap_citation="NIAID ACTT-1 Statistical Analysis Plan amended March/April 2020 prior to unblinding (documented in NEJM Methods PMC7262788)",
        publications=[LinkedPublicationSeed("32445440", "PMC7262788", "PRIMARY", "ACTT-1 remdesivir primary report (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT04401579",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["baricitinib", "Olumiant", "remdesivir", "ACTT-2"],
        condition_plain="hospitalized COVID-19 pneumonia",
        publications=[LinkedPublicationSeed("33306283", "PMC7745180", "PRIMARY", "ACTT-2 baricitinib plus remdesivir report (NEJM)")],
    ),
    TrialCohortEntry(
        nct_id="NCT04492475",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["interferon beta-1a", "Rebif", "remdesivir", "ACTT-3"],
        condition_plain="hospitalized COVID-19 pneumonia",
        publications=[LinkedPublicationSeed("34672949", "PMC8523116", "PRIMARY", "ACTT-3 interferon beta-1a plus remdesivir (Lancet Respir Med)")],
    ),
    TrialCohortEntry(
        nct_id="NCT04885530",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["ivermectin", "Stromectol", "fluticasone", "fluvoxamine", "ACTIV-6"],
        condition_plain="outpatient mild-to-moderate COVID-19",
        publications=[LinkedPublicationSeed("36269889", "PMC9706804", "PRIMARY", "ACTIV-6 outpatient ivermectin trial (JAMA)")],
    ),
    TrialCohortEntry(
        nct_id="NCT04322682",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["colchicine", "Colcrys", "Mitigare", "COLCORONA"],
        condition_plain="community-treated COVID-19",
        publications=[LinkedPublicationSeed("34051877", "PMC8159193", "PRIMARY", "COLCORONA outpatient colchicine trial (Lancet Respir Med)")],
    ),
    TrialCohortEntry(
        nct_id="NCT04510194",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["metformin", "Glucophage", "ivermectin", "fluvoxamine", "COVID-OUT"],
        condition_plain="early outpatient SARS-CoV-2 infection",
        publications=[LinkedPublicationSeed("36597543", "PMC9810227", "PRIMARY", "COVID-OUT metformin/ivermectin/fluvoxamine factorial RCT")],
    ),
    TrialCohortEntry(
        nct_id="NCT02836899",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["nitric oxide", "cardiac surgery", "acute kidney injury"],
        condition_plain="cardiac surgery hemolysis and kidney protection",
        publications=[LinkedPublicationSeed("29485926", "PMC5846618", "PRIMARY", "Nitric oxide in cardiac surgery randomized trial")],
    ),
    TrialCohortEntry(
        nct_id="NCT04334148",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["hydroxychloroquine", "Plaquenil", "HERO-HCQ"],
        condition_plain="pre-exposure COVID-19 prophylaxis in healthcare workers",
        publications=[LinkedPublicationSeed("36682681", "PMC9851717", "PRIMARY", "HERO-HCQ prophylaxis RCT (JAMA Intern Med)")],
    ),
    TrialCohortEntry(
        nct_id="NCT00315302",
        cohort_source="LANDMARK_REFERENCE_DEV",
        drug_aliases=["atropine", "amblyopia", "PEDIG"],
        condition_plain="childhood moderate amblyopia vision loss",
        publications=[LinkedPublicationSeed("19139333", "PMC2713107", "PRIMARY", "PEDIG randomized trial of atropine regimens for childhood amblyopia")],
    ),
    TrialCohortEntry(
        nct_id="NCT02670551",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["cariprazine", "Vraylar", "RGH-188"],
        condition_plain="bipolar I depression",
        publications=[LinkedPublicationSeed("31628698", "PMC7318333", "PRIMARY", "Phase 3 cariprazine bipolar I depression RCT")],
    ),
    TrialCohortEntry(
        nct_id="NCT02425111",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["vedolizumab", "Entyvio", "MLN0002"],
        condition_plain="ulcerative colitis mucosal healing",
        publications=[LinkedPublicationSeed("38298861", "PMC10829592", "PRIMARY", "Vedolizumab mucosal healing trial")],
    ),
    TrialCohortEntry(
        nct_id="NCT02553798",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["glycopyrronium", "Qbrexza", "DRM04"],
        condition_plain="primary axillary hyperhidrosis long-term safety",
        publications=[LinkedPublicationSeed("31111409", "PMC6687675", "PRIMARY", "Glycopyrronium tosylate long-term safety study")],
    ),
    TrialCohortEntry(
        nct_id="NCT01689532",
        cohort_source="LANDMARK_REFERENCE_DEV",
        drug_aliases=["sirukumab", "CNTO 136", "adalimumab"],
        condition_plain="active rheumatoid arthritis",
        publications=[LinkedPublicationSeed("29514712", "PMC5842593", "PRIMARY", "SIRROUND-D sirukumab Phase 3 rheumatoid arthritis RCT")],
    ),
    TrialCohortEntry(
        nct_id="NCT03250377",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["brivaracetam", "Briviact", "ucb34714"],
        condition_plain="pediatric and adult focal epilepsy seizures",
        publications=[LinkedPublicationSeed("40549270", "PMC12394343", "PRIMARY", "Brivaracetam Phase 3 efficacy and safety study")],
    ),
    TrialCohortEntry(
        nct_id="NCT04472611",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["colchicine", "rosuvastatin", "Crestor", "ACT outpatient"],
        condition_plain="non-critically ill symptomatic COVID-19",
        publications=[LinkedPublicationSeed("36828654", "PMC9971831", "PRIMARY", "ACT colchicine and rosuvastatin factorial RCT")],
    ),
    TrialCohortEntry(
        nct_id="NCT03521141",
        cohort_source="CENSUS_2017_2026",
        drug_aliases=["varenicline", "Chantix", "nicotine patch", "PRISM"],
        condition_plain="precision smoking cessation treatment",
        publications=[LinkedPublicationSeed("38491559", "PMC10941447", "PRIMARY", "PRISM smoking cessation trial")],
    ),
]

_DATA_CORPUS_DIR = Path(__file__).resolve().parents[1] / "data_corpus"
EXPANDED_MANIFEST_PATH = _DATA_CORPUS_DIR / "modern_compare_10000_manifest.json"
LEGACY_1000_MANIFEST_PATH = _DATA_CORPUS_DIR / "modern_compare_1000_manifest.json"
LEGACY_500_MANIFEST_PATH = _DATA_CORPUS_DIR / "modern_compare_500_manifest.json"


def entry_from_dict(raw: Dict[str, Any]) -> TrialCohortEntry:
    pubs = [
        LinkedPublicationSeed(
            pmid=str(p["pmid"]),
            pmcid=str(p.get("pmcid") or ""),
            paper_scope=str(p.get("paper_scope", "PRIMARY")),
            scope_note=str(p.get("scope_note", "")),
            text_tier=str(
                p.get("text_tier")
                or ("FULLTEXT_PMC_JATS_XML" if str(p.get("pmcid") or "").startswith("PMC") else "PUBMED_STRUCTURED_ABSTRACT")
            ),
        )
        for p in raw.get("publications", [])
    ]
    return TrialCohortEntry(
        nct_id=str(raw["nct_id"]),
        cohort_source=str(raw.get("cohort_source", "CENSUS_2017_2026")),
        drug_aliases=[str(a) for a in raw.get("drug_aliases", [])],
        condition_plain=str(raw.get("condition_plain", "")),
        publications=pubs,
        compare_sheet_id=raw.get("compare_sheet_id"),
        historical_archive_url=raw.get("historical_archive_url"),
        documented_v_baseline_measure=raw.get("documented_v_baseline_measure"),
        documented_v_baseline_time_frame=raw.get("documented_v_baseline_time_frame"),
        documented_v_baseline_date=raw.get("documented_v_baseline_date"),
        documented_amendment_date=raw.get("documented_amendment_date"),
        documented_pre_unblinding_sap=bool(raw.get("documented_pre_unblinding_sap", False)),
        documented_sap_citation=raw.get("documented_sap_citation"),
    )


def serialize_cohort_entries(entries: List[TrialCohortEntry]) -> List[Dict[str, Any]]:
    return [asdict(e) for e in entries]


def load_benchmark_cohort(manifest_path: Optional[Path] = None) -> List[TrialCohortEntry]:
    """Merge CURATED_28_COHORT with auto-discovered RCTs from `modern_compare_10000_manifest.json`."""
    if manifest_path is not None:
        target_path = manifest_path
    elif EXPANDED_MANIFEST_PATH.exists():
        target_path = EXPANDED_MANIFEST_PATH
    elif LEGACY_1000_MANIFEST_PATH.exists():
        target_path = LEGACY_1000_MANIFEST_PATH
    else:
        target_path = LEGACY_500_MANIFEST_PATH
    merged: List[TrialCohortEntry] = list(CURATED_28_COHORT)
    seen_ncts = {e.nct_id for e in merged}
    seen_pairs = {(e.nct_id, p.pmid) for e in merged for p in e.publications}

    if target_path.exists():
        raw_items = json.loads(target_path.read_text(encoding="utf-8"))
        for item in raw_items:
            entry = entry_from_dict(item)
            if entry.nct_id in seen_ncts:
                continue
            clean_pubs = [p for p in entry.publications if (entry.nct_id, p.pmid) not in seen_pairs]
            if not clean_pubs:
                continue
            for p in clean_pubs:
                seen_pairs.add((entry.nct_id, p.pmid))
            seen_ncts.add(entry.nct_id)
            if len(clean_pubs) != len(entry.publications):
                d = asdict(entry)
                d["publications"] = [asdict(p) for p in clean_pubs]
                entry = entry_from_dict(d)
            merged.append(entry)

    return merged


BENCHMARK_COHORT: List[TrialCohortEntry] = load_benchmark_cohort()


def reload_in_place(manifest_path: Optional[Path] = None) -> List[TrialCohortEntry]:
    """Refresh `BENCHMARK_COHORT` list in place after bulk auto-discovery completes."""
    fresh = load_benchmark_cohort(manifest_path)
    BENCHMARK_COHORT.clear()
    BENCHMARK_COHORT.extend(fresh)
    return BENCHMARK_COHORT
