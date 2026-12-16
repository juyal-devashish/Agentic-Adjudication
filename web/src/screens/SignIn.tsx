import { Alert, Button, PasswordInput, Radio, Stack, Text, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ErrorNote, Loading } from "../components/states";
import { api, type Person } from "../lib/api";
import { personNote } from "../lib/people";

/** Demo sign-in: choose a synthetic person and enter the demo password. Production needs
 * single sign-on; the server refuses to run this with APP_ENV=production. */
export function SignIn() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const people = useQuery({
    queryKey: ["people"],
    queryFn: () => api<{ people: (Person & { studies: number })[]; organisation: string }>("/session/people"),
  });
  const [chosen, setChosen] = useState<string>(params.get("user") ?? "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function signIn() {
    setBusy(true);
    setError(null);
    try {
      await api("/session", { body: { user_id: chosen, password } });
      qc.clear();
      const next = params.get("next");
      navigate(next && next.startsWith("/") ? next : "/", { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="band">Synthetic data only. Demo sign-in: not for real patients.</div>
      <main className="sheet signin">
        <Title order={1} className="page-title">
          Sign in
        </Title>
        <p className="lede">
          {people.data?.organisation ? `${people.data.organisation}, ` : ""}event adjudication. This demo lets you
          choose who you are. The real tool will use your company account.
        </p>
        {people.isPending && <Loading what="the demo people" />}
        {people.isError && <ErrorNote error={people.error} retry={() => people.refetch()} />}
        {people.data && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void signIn();
            }}
          >
            <Stack gap="lg">
              <Radio.Group label="Who are you?" value={chosen} onChange={setChosen}>
                <Stack gap={6} mt="xs">
                  {people.data.people.map((p) => (
                    <Radio
                      key={p.id}
                      value={p.id}
                      label={
                        <span className="person-row">
                          <strong>{p.name}</strong>
                          <span className="quiet">
                            {[personNote(p), p.studies > 1 ? `${p.studies} studies` : p.studies === 0 ? "no study yet" : ""]
                              .filter(Boolean)
                              .join(", ")}
                          </span>
                        </span>
                      }
                    />
                  ))}
                </Stack>
              </Radio.Group>
              <PasswordInput
                label="Password"
                description="Every demo person's password is demo."
                value={password}
                onChange={(e) => setPassword(e.currentTarget.value)}
                autoComplete="current-password"
              />
              {error && (
                <Alert color="red" variant="light">
                  {error}
                </Alert>
              )}
              <div>
                <Button type="submit" loading={busy} disabled={!chosen || !password}>
                  Sign in
                </Button>
              </div>
              <Text size="sm" c="gray.6">
                Roles are simulated in this demo: anyone can sign in as anyone.
              </Text>
            </Stack>
          </form>
        )}
      </main>
    </>
  );
}
