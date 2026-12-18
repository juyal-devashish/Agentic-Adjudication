import type { ComponentType } from "react";
import type { TabProps } from "./CaseScreen";
import { AeForm } from "./AeForm";
import { Assignments } from "./Assignments";
import { Committee } from "./Committee";
import { Documents } from "./Documents";
import { Outcome } from "./Outcome";
import { QualityCheck } from "./QualityCheck";
import { Record } from "./Record";
import { Required } from "./Required";
import { Review } from "./Review";

/** The screen behind each case tab (adjud/api/routes_core.tabs_for decides who sees which). */
export const TAB_SCREENS: Record<string, ComponentType<TabProps>> = {
  ae_form: AeForm,
  documents: Documents,
  qc: QualityCheck,
  required: Required,
  review: Review,
  committee: Committee,
  assignments: Assignments,
  outcome: Outcome,
  record: Record,
};
