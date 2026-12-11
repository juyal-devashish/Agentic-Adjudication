import { Alert, Button, Group, Modal, PasswordInput, Stack, Text } from "@mantine/core";
import { useState, type ReactNode } from "react";

type Props = {
  opened: boolean;
  onClose: () => void;
  title: string;
  /** What the signature means, in one or two sentences. */
  meaning: ReactNode;
  signer: string;
  /** The button's words, e.g. "Sign and submit". */
  action: string;
  onSign: (password: string) => Promise<unknown>;
};

/** The one place a person signs: what the signature means, their password, one button. */
export function SignDialog({ opened, onClose, title, meaning, signer, action, onSign }: Props) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function sign() {
    setBusy(true);
    setError(null);
    try {
      await onSign(password);
      setPassword("");
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={<strong>{title}</strong>} size="lg">
      <Stack gap="md">
        <div className="measure">{meaning}</div>
        <Text size="sm" c="gray.6">
          An electronic signature by {signer}. It is recorded in the case's audit trail with the
          files it covers. Demo password: demo.
        </Text>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sign();
          }}
        >
          <Stack gap="md">
            <PasswordInput
              label={`Password for ${signer}`}
              value={password}
              onChange={(e) => setPassword(e.currentTarget.value)}
              autoFocus
              autoComplete="current-password"
            />
            {error && (
              <Alert color="red" variant="light">
                {error}
              </Alert>
            )}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" loading={busy} disabled={!password}>
                {action}
              </Button>
            </Group>
          </Stack>
        </form>
      </Stack>
    </Modal>
  );
}
