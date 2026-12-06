import type { Metadata } from "next";
import { AreaDials } from "@/components/app/assessment/AreaDials";
import { DispatchQueue } from "@/components/app/assessment/DispatchQueue";
import { ReadinessHeatmap } from "@/components/app/assessment/ReadinessHeatmap";
import { SectionHeading } from "@/components/app/assessment/SectionHeading";
import { AssessmentAssistant } from "@/components/app/AssessmentAssistant";
import { ExposureWindowCard, OrgProfileCard } from "@/components/app/DataProtection";
import { AccessDenied, AccessSummary, PageHeader } from "@/components/app/page-parts";
import { CountUp } from "@/components/ui/CountUp";
import { RingGauge } from "@/components/ui/gauges";
import { Meter, SegmentMeter } from "@/components/ui/Meter";
import { Panel } from "@/components/ui/Panel";
import { Stat } from "@/components/ui/Stat";
import { getAssessment, getDataProtection, getOrgProfile } from "@/lib/data";
import { can } from "@/lib/permissions";
import { requireSession } from "@/lib/session";
import { readinessStatus } from "@/lib/simulator";
import { STATUS_TONE } from "@/lib/tokens";
import { getFeature } from "@/mock/features";

export const metadata: Metadata = { title: "Assessment · Quantinnel" };

export default async function AssessmentPage() {
  const session = await requireSession();
  const feature = getFeature("assessment");
  if (!feature) return null;
  if (!can(session, feature.permission)) {
    return <AccessDenied feature={feature} session={session} />;
  }

  const [data, protection, profile] = await Promise.all([
    getAssessment(),
    getDataProtection(),
    getOrgProfile(),
  ]);
  const overall = Math.round(
    data.areas.reduce((sum, area) => sum + area.score, 0) / data.areas.length,
  );
  const overallTone = STATUS_TONE[readinessStatus(overall)];
  const atRisk = data.areas.filter((area) => readinessStatus(area.score) === "at_risk");
  const coveragePercent = Math.round((data.coverage.assessed / data.coverage.total) * 100);

  return (
    <>
      <PageHeader title={feature.label} summary={feature.summary} />
      <p className="hud-label mt-4 flex flex-wrap gap-x-3 gap-y-1">
        <span>Last assessed {data.lastAssessed}</span>
        <span aria-hidden="true" className="text-accent/50">
          /
        </span>
        <span>{data.rubric}</span>
        <span aria-hidden="true" className="text-accent/50">
          /
        </span>
        <span>Higher scores are better</span>
      </p>
      <AccessSummary session={session} permissions={feature.pagePermissions} />

      {/* Baseline statistics */}
      <section aria-label="Baseline statistics" className="kpi-strip mt-section grid gap-grid sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Average area score"
          value={<CountUp value={overall} />}
          unit="/ 100"
          tone={overallTone}
          caption="Across all six areas"
          aside={<RingGauge value={overall} tone={overallTone} ticks={false} thickness={9} className="size-16" />}
        />
        <Stat
          label="Assessment coverage"
          value={<CountUp value={coveragePercent} />}
          unit="%"
          caption={`${data.coverage.assessed} of ${data.coverage.total} applications assessed`}
        >
          <Meter value={coveragePercent} />
        </Stat>
        <Stat
          label="Input confidence"
          value={<CountUp value={data.confidence} />}
          unit="%"
          caption="Scores work with partial inputs; confidence rises as evidence is added."
        >
          <SegmentMeter value={data.confidence} />
        </Stat>
        <Stat
          label="Areas at risk"
          value={<CountUp value={atRisk.length} />}
          unit={`of ${data.areas.length}`}
          tone="risk"
          valueTone="risk"
          caption={`${atRisk.map((area) => area.label).join(" and ")} score below 50`}
        />
      </section>

      {/* Area scores and what drives them */}
      <section aria-labelledby="areas-heading" className="mt-section">
        <SectionHeading
          id="areas-heading"
          eyebrow="Six areas · 0 to 100"
          title="Readiness by area"
          aside={<p className="hud-label">75+ on track · 50–74 needs attention · below 50 at risk</p>}
        />
        <div className="mt-5">
          <AreaDials areas={data.areas} />
        </div>
      </section>

      <div className="mt-grid grid gap-grid xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <Panel
          title="Readiness heatmap"
          code="HM-5×6"
          description="Each area scored on five factors. Higher is better."
        >
          <ReadinessHeatmap factors={data.heatmapFactors} rows={data.heatmap} />
        </Panel>

        <Panel
          title="Recommended actions"
          code={`${data.actions.length} queued`}
          description="From this assessment, highest priority first."
        >
          <DispatchQueue actions={data.actions} />
        </Panel>
      </div>

      {/* Risk context: how long data is exposed, and who we're compared with */}
      <section aria-labelledby="context-heading" className="mt-section">
        <SectionHeading id="context-heading" eyebrow="Exposure and peers" title="Risk context" />
        <div className="mt-5 grid gap-grid lg:grid-cols-2">
          <div className="[&>section]:h-full">
            <ExposureWindowCard data={protection.exposure} />
          </div>
          <div className="[&>section]:h-full">
            <OrgProfileCard profile={profile} />
          </div>
        </div>
      </section>

      {/* The integrated assistant (apps/decision-cortex, via app/api/chat) */}
      <div className="mt-section">
        <AssessmentAssistant enabled={can(session, "ai:invoke")} />
      </div>
    </>
  );
}
