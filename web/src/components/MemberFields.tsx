import { Checkbox, Select } from "@mantine/core";

export type Option = { value: string; label: string };
export type Membership = { user: string; role: string; site: string | null; chair: boolean };

/** The role in a study, and for a site user the site, for an adjudicator whether they
 * chair. Used where the Database Programmer adds a member and where the Admin changes a
 * role (P-74). */
export function MemberFields({
  m,
  set,
  roles,
  sites,
}: {
  m: Membership;
  set: (m: Membership) => void;
  roles: Option[];
  sites: Option[];
}) {
  return (
    <>
      <Select
        label="Role in this study"
        data={roles}
        value={m.role}
        allowDeselect={false}
        onChange={(v) => v && set({ ...m, role: v, site: v === "site" ? m.site : null, chair: v === "adjudicator" && m.chair })}
      />
      {m.role === "site" && <Select label="Site" data={sites} value={m.site} allowDeselect={false} onChange={(v) => set({ ...m, site: v })} />}
      {m.role === "adjudicator" && (
        <Checkbox label="Chairs the adjudication committee" checked={m.chair} onChange={(e) => set({ ...m, chair: e.currentTarget.checked })} />
      )}
    </>
  );
}
