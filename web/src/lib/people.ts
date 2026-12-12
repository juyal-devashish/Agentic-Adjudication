/** A person's role words, unless their name already says them: the demo people are named
 * by role ("Site user 101", "Data Manager"), so a label need not repeat it. */
export function roleUnlessNamed(name: string, roleWords: string): string {
  return roleWords && name.toLowerCase().includes(roleWords.toLowerCase()) ? "" : roleWords;
}

/** "Larkfield General Hospital" for Site user 101, "committee Chair" for Adjudicator A. */
export function personNote(p: {
  name: string;
  role_words: string;
  site_name?: string | null;
  chair?: boolean;
}): string {
  return [roleUnlessNamed(p.name, p.role_words), p.site_name, p.chair ? "committee Chair" : ""]
    .filter(Boolean)
    .join(", ");
}
