/**
 * Zero-Server Client-Side 1-Page Vector PDF Generator ("Questions for My Doctor", `%PDF-1.4`).
 *
 * Generates a calm, respectful, clinician-friendly 1-page letter-size PDF (`612 x 792 pt`)
 * anchored to exact federal `ClinicalTrials.gov` rows and `PubMed` citations — 100% locally in RAM
 * with zero external libraries, zero network egress, exact UTF-8 byte `xref`/`/Length` offsets (`M10`),
 * and zero footer truncation (`M9`).
 */

import { PubAuditCard } from "./shard_client.ts";

function sanitizePdfAscii(text: string): string {
  return text
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/[\u2010\u2011\u2012\u2013\u2014\u2212]/g, "-")
    .replace(/\u2122/g, "(TM)")
    .replace(/\u00AE/g, "(R)")
    .replace(/\u00A7/g, "Sec.")
    .replace(/\u00B1/g, "+/-")
    .replace(/\u00B7/g, "*")
    .replace(/\u2265/g, ">=")
    .replace(/\u2264/g, "<=")
    .replace(/\u00D7/g, "x")
    .replace(/\u00DF/g, "ss")
    .replace(/[\u03BC\u00B5]/g, "u")
    .replace(/[\u0394\u2206]/g, "Delta ")
    .replace(/\u03B1/g, "alpha")
    .replace(/\u03B2/g, "beta")
    .replace(/\u03B3/g, "gamma")
    .replace(/\u03B4/g, "delta")
    .replace(/\u03B5/g, "epsilon")
    .replace(/\u03C4/g, "tau")
    .replace(/\u00C5/g, "A")
    .replace(/\u221E/g, "inf")
    .replace(/\u00B0/g, " deg")
    .replace(/\u2192/g, "->")
    .replace(/\u2248/g, "~")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\x20-\x7E]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function escapePdfString(text: string): string {
  return sanitizePdfAscii(text)
    .replace(/\\/g, "\\\\")
    .replace(/\(/g, "\\(")
    .replace(/\)/g, "\\)");
}

function wrapText(text: string, maxChars: number): string[] {
  const words = sanitizePdfAscii(text).split(" ").filter(Boolean);
  const lines: string[] = [];
  let cur = "";
  for (const rawWord of words) {
    // Split overlong single tokens (e.g. URLs/DOIs) so no line ever exceeds page margin (`Pass B P2`)
    const chunks: string[] = [];
    if (rawWord.length <= maxChars) {
      chunks.push(rawWord);
    } else {
      for (let i = 0; i < rawWord.length; i += maxChars - 2) {
        chunks.push(rawWord.slice(i, i + maxChars - 2));
      }
    }
    for (const w of chunks) {
      if (!cur) {
        cur = w;
      } else if (cur.length + 1 + w.length <= maxChars) {
        cur += " " + w;
      } else {
        lines.push(cur);
        cur = w;
      }
    }
  }
  if (cur) lines.push(cur);
  return lines;
}

function capChars(s: string, maxLen: number): string {
  const clean = sanitizePdfAscii(s);
  return clean.length <= maxLen ? clean : clean.slice(0, maxLen - 3).trimEnd() + "...";
}

export function generateDoctorQuestionPdfBytes(card: PubAuditCard): Uint8Array {
  const enc = new TextEncoder();
  const ops: string[] = [];

  // Pre-compute footer geometry first so body lines never overlap the statutory notice box (`Pass B P2`)
  const footerLines = wrapText(card.patient_view_6th_grade.statutory_notice, 108);
  const boxHeight = Math.max(36, footerLines.length * 9.0 + 10);
  const boxBottom = 16;
  const bodyFloorY = boxBottom + boxHeight + 10;

  // Header banner (wrapped/clipped sub-line so long journal citations never run past x=576 pt)
  ops.push("0.09 0.16 0.28 rg");
  ops.push("36 728 540 44 re f");
  ops.push("1 1 1 rg");
  ops.push(`BT /F2 13.5 Tf 46 752 Td (${escapePdfString("TrialGlass - 1-Page Questions for My Clinician")}) Tj ET`);
  const citeLine = capChars(
    `Federal Registry ID: ${card.nct_id} | Published Study: PMID:${card.pmid} (${card.journal}, ${card.pub_year})`,
    96,
  );
  ops.push(`BT /F1 8.5 Tf 46 737 Td (${escapePdfString(citeLine)}) Tj ET`);

  let y = 710;
  const writeHeading = (heading: string) => {
    if (y < bodyFloorY + 14) return;
    ops.push("0.08 0.20 0.36 rg");
    ops.push(`BT /F2 10.2 Tf 42 ${y.toFixed(1)} Td (${escapePdfString(capChars(heading, 88))}) Tj ET`);
    y -= 13.0;
  };

  const writeBodyParagraph = (paragraph: string, maxChars = 94, font = "/F1", size = 8.6, leading = 11.0) => {
    ops.push("0.12 0.14 0.18 rg");
    for (const ln of wrapText(paragraph, maxChars)) {
      if (y < bodyFloorY) break;
      ops.push(`BT ${font} ${size} Tf 46 ${y.toFixed(1)} Td (${escapePdfString(ln)}) Tj ET`);
      y -= leading;
    }
    y -= 2.5;
  };

  writeHeading(`Study Overview (${capChars(card.condition_plain, 64)})`);
  writeBodyParagraph(`Article Title: ${capChars(card.title, 260)}`);
  writeBodyParagraph(
    `Evidence Summary Status: ${card.overall_badge} | Outcome Check: ${card.outcome_audit.status} | Safety Table Check: ${card.sae_audit.status}`,
    92,
    "/F2",
    8.5,
    10.8,
  );

  writeHeading("1. Plain-Language Federal Registry vs. Published Study Summary");
  writeBodyParagraph(
    `Study Goal (${card.patient_view_6th_grade.outcome_card.badge}): ${card.patient_view_6th_grade.outcome_card.headline} - ${capChars(card.patient_view_6th_grade.outcome_card.plain_explanation, 360)}`,
  );
  writeBodyParagraph(
    `Safety Table (${card.patient_view_6th_grade.safety_card.badge}): ${card.patient_view_6th_grade.safety_card.headline} - ${capChars(card.patient_view_6th_grade.safety_card.plain_explanation, 320)}`,
  );

  writeHeading("2. Official Numbers Side-by-Side (ClinicalTrials.gov vs. Article)");
  const reg = card.sae_audit.registry;
  const pub = card.sae_audit.publication;
  writeBodyParagraph(
    `U.S. ClinicalTrials.gov (${card.nct_id}): ${reg.total_serious_affected} participants with Serious Adverse Events, ${reg.total_deaths_affected} deaths across N=${reg.num_at_risk} participants (Time Frame: ${capChars(reg.time_frame, 110)}).`,
  );
  writeBodyParagraph(
    `Published Article (PMID:${card.pmid}): Abstract includes numeric SAE total = ${pub.abstract_has_numeric_sae_count ? "Yes" : "No"}; Parsed article SAE count = ${pub.reported_sae_total ?? "Not tabulated as single total"} (Observation window: ${capChars(pub.time_frame, 110)}).`,
  );

  writeHeading("3. Three Calm Questions for Today's Appointment");
  for (const q of card.patient_view_6th_grade.questions_for_doctor) {
    writeBodyParagraph(capChars(q, 520), 94, "/F1", 8.5, 10.6);
  }

  // Statutory non-device & public-record footer box (renders all wrapped lines without truncation — M9)
  ops.push("0.94 0.95 0.97 rg");
  ops.push(`36 ${boxBottom} 540 ${boxHeight.toFixed(1)} re f`);
  ops.push("0.25 0.28 0.33 rg");
  let fy = boxBottom + boxHeight - 10;
  for (const fl of footerLines) {
    if (fy < boxBottom + 3) break;
    ops.push(`BT /F1 7.3 Tf 44 ${fy.toFixed(1)} Td (${escapePdfString(fl)}) Tj ET`);
    fy -= 9.0;
  }

  const streamContent = ops.join("\n");
  const streamByteLen = enc.encode(streamContent).byteLength;

  const objects: string[] = [
    "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
    "2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
    "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
    "4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    "5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
    `6 0 obj\n<< /Length ${streamByteLen} >>\nstream\n${streamContent}\nendstream\nendobj\n`,
  ];

  // Assemble PDF via exact byte-offset tracking (`TextEncoder` byte lengths — M10)
  const chunks: Uint8Array[] = [];
  let byteCursor = 0;
  const pushStr = (s: string) => {
    const b = enc.encode(s);
    chunks.push(b);
    byteCursor += b.byteLength;
  };

  pushStr("%PDF-1.4\n");
  const offsets: number[] = [0];
  for (const obj of objects) {
    offsets.push(byteCursor);
    pushStr(obj);
  }
  const xrefOffset = byteCursor;
  pushStr(`xref\n0 ${objects.length + 1}\n`);
  pushStr("0000000000 65535 f \n");
  for (let i = 1; i < offsets.length; i++) {
    pushStr(`${String(offsets[i]).padStart(10, "0")} 00000 n \n`);
  }
  pushStr(`trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`);

  const out = new Uint8Array(byteCursor);
  let pos = 0;
  for (const c of chunks) {
    out.set(c, pos);
    pos += c.byteLength;
  }
  return out;
}

export function triggerDoctorPdfDownload(card: PubAuditCard): void {
  const bytes = generateDoctorQuestionPdfBytes(card);
  const blob = new Blob([bytes.slice().buffer], { type: "application/pdf" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `TrialGlass_Doctor_Questions_${card.nct_id}_PMID${card.pmid}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
