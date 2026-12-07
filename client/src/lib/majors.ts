import type {
	AdmissionMethod,
	AdmissionRequirement,
	ExamType,
	MajorWithRequirements,
	MajorYear,
} from "@/types";

/** Format a điểm chuẩn: drop trailing zeros (24 not 24.00, 24.5 not 24.50). */
export function formatScore(score: number): string {
	return score % 1 === 0
		? score.toFixed(0)
		: score.toFixed(2).replace(/\.?0+$/, "");
}

export const TUITION_UNIT_LABEL: Record<string, string> = {
	PerCredit: "tín chỉ",
	PerSemester: "học kỳ",
	PerYear: "năm",
};

/** Format a tuition fee as a concrete amount (max null) or a range (min – max). */
export function formatTuition(
	min: number,
	max: number | null,
	unit: string | null,
): string {
	const suffix = unit ? (TUITION_UNIT_LABEL[unit] ?? "năm") : "năm";
	const inMillions = min >= 1_000_000 && (max == null || max >= 1_000_000);
	const fmt = (v: number) => {
		if (!inMillions) return v.toLocaleString("vi-VN");
		const millions = v / 1_000_000;
		return millions % 1 === 0 ? millions.toFixed(0) : millions.toFixed(1);
	};
	const unitWord = inMillions ? "triệu đồng" : "đồng";
	const amount =
		max != null && max !== min ? `${fmt(min)} – ${fmt(max)}` : fmt(min);
	return `${amount} ${unitWord}/${suffix}`;
}

/**
 * Block key: one block per method lineage (code) and scale, so scores on different
 * scales never share a table block or a chart axis even if a school reused a code.
 */
const methodKey = (r: AdmissionRequirement) =>
	`${r.method.code}|${r.method.maxScore}`;

export function uniqueSorted<T>(arr: T[]): T[] {
	return [...new Set(arr)].sort() as T[];
}

/** One merged group of combos plus its per-year score line (years ascending). */
export interface ScoreSeries {
	// merged combos that share the same per-year scores, e.g. ["A00","A01"];
	// empty = "mọi tổ hợp" (one cutoff for every combo, or a method without combos)
	combos: string[];
	points: { year: number; score: number | null }[]; // null = chưa công bố
}

/** All score series for one method (one chart facet / one table block). */
export interface MethodSeries {
	key: string;
	method: AdmissionMethod; // as of the latest year in the block
	years: number[]; // ascending
	series: ScoreSeries[];
}

// Marks the "every combo" column so it never merges with a real combo.
const ALL_COMBOS = "";

/**
 * Build per-method merged score series from a major's requirements — the single
 * source of truth behind both the điểm-chuẩn table and the trend chart. Combos whose
 * per-year score signature is identical (incl. nulls) merge into one series, so a school
 * where A00/A01/D01/D07 share the same cutoff each year shows one line/column, while a
 * combo missing some years stays separate. Years are ascending (the table reverses for
 * display). Blocks are ordered by the method's latest year (newest first), then code.
 */
export function buildScoreSeries(reqs: AdmissionRequirement[]): MethodSeries[] {
	const byKey: Record<string, AdmissionRequirement[]> = {};
	for (const r of reqs) {
		(byKey[methodKey(r)] ??= []).push(r);
	}
	return Object.entries(byKey)
		.map(([key, rows]) => {
			const latest = rows.reduce((a, b) => (b.year > a.year ? b : a));
			const years = uniqueSorted(rows.map((r) => r.year));

			// year → combo → score; a row covering several combos fills each of them.
			const lookup: Record<number, Record<string, number | null>> = {};
			for (const r of rows) {
				const combos =
					r.subjectCombinations.length > 0 ? r.subjectCombinations : [ALL_COMBOS];
				for (const c of combos) {
					(lookup[r.year] ??= {})[c] = r.score;
				}
			}
			const keys = uniqueSorted(
				rows.flatMap((r) =>
					r.subjectCombinations.length > 0 ? r.subjectCombinations : [ALL_COMBOS],
				),
			);

			const bySig = new Map<string, string[]>();
			const order: string[][] = [];
			for (const combo of keys) {
				const sig =
					(combo === ALL_COMBOS ? "all:" : "") +
					years
						.map((y) => {
							const s = lookup[y]?.[combo];
							return s == null ? "·" : String(s);
						})
						.join("|");
				const existing = bySig.get(sig);
				if (existing) {
					existing.push(combo);
				} else {
					const arr = [combo];
					bySig.set(sig, arr);
					order.push(arr);
				}
			}

			const series: ScoreSeries[] = order.map((group) => ({
				combos: group.filter((c) => c !== ALL_COMBOS),
				points: years.map((y) => ({
					year: y,
					score: lookup[y]?.[group[0]] ?? null,
				})),
			}));

			return { key, method: latest.method, years, series };
		})
		.sort(
			(a, b) =>
				b.years[b.years.length - 1] - a.years[a.years.length - 1] ||
				a.method.code.localeCompare(b.method.code),
		);
}

/** "Thang 100" style suffix for a method's score scale. */
export const scaleLabel = (m: AdmissionMethod) => `thang ${formatScore(m.maxScore)}`;

/** ≥2 distinct years with a published (non-null) score — enough to draw a trend. */
export function hasScoreTrend(s: MethodSeries): boolean {
	const scoredYears = new Set<number>();
	for (const series of s.series) {
		for (const p of series.points) {
			if (p.score != null) scoredYears.add(p.year);
		}
	}
	return scoredYears.size >= 2;
}

export const hasPublishedScore = (m: MajorWithRequirements) =>
	m.admissionRequirements.some((r) => r.score != null);

// "Ngành mới": the school published the combos (đề án) but no cutoff in any year yet.
// A major with no admission-requirement rows at all is "chưa có dữ liệu", not new.
export const isNewMajor = (m: MajorWithRequirements) =>
	m.admissionRequirements.length > 0 && !hasPublishedScore(m);

/**
 * Latest-year điểm chuẩn for a major, scoped to the methods directly comparable with
 * the quick-search exam type (so THPT's 0–30 scale never mixes with ĐGNL's 0–1200 or a
 * composite's 0–100). Picks the most recent year that has a published cutoff, then the
 * min/max score across combos that year.
 * Returns null when the major has no published cutoff for this exam type.
 */
export function latestCutoff(
	m: MajorWithRequirements,
	examType: ExamType,
): { year: number; min: number; max: number } | null {
	const scored = m.admissionRequirements.filter(
		(r) => r.quickExam === examType && r.score != null,
	);
	if (scored.length === 0) return null;
	const year = Math.max(...scored.map((r) => r.year));
	const scores = scored
		.filter((r) => r.year === year)
		.map((r) => r.score as number);
	return { year, min: Math.min(...scores), max: Math.max(...scores) };
}

/** Năm tuyển sinh Y → năm học "Y–Y+1" (tuyển sinh 2025 → nhập học năm học 2025–2026). */
export function formatAcademicYear(year: number): string {
	return `${year}–${year + 1}`;
}

/**
 * The most recent MajorYear carrying a published tuition, or null. Falls back past
 * years whose tuition is still unpublished (e.g. a 2026 row with only quota), so the
 * UI can show last year's figure instead of nothing — mirrors `latestCutoff`.
 */
export const latestTuition = (m: MajorWithRequirements): MajorYear | null =>
	m.years.find((y) => y.tuitionFeeMin != null) ?? null;

/** True when the displayed tuition comes from an older year than the newest row. */
export const isTuitionFallback = (m: MajorWithRequirements): boolean => {
	const t = latestTuition(m);
	return t != null && t.year !== m.years[0]?.year;
};

/**
 * Latest published tuition string for a major, or null when no year has one.
 * When falling back to an older year, the academic year is appended so the
 * reader knows the figure is not this year's: "25 triệu đồng/năm (2025–2026)".
 */
export const majorTuition = (m: MajorWithRequirements): string | null => {
	const t = latestTuition(m);
	if (t?.tuitionFeeMin == null) return null;
	const text = formatTuition(
		t.tuitionFeeMin,
		t.tuitionFeeMax,
		t.tuitionFeeUnit,
	);
	return isTuitionFallback(m)
		? `${text} (${formatAcademicYear(t.year)})`
		: text;
};
