import { Alert, Button, Group, Loader, Text } from "@mantine/core";
import type { ReactNode } from "react";
import type { Ink } from "../lib/api";

/** A state in words, inked only where it means good or needs attention. */
export function StatusWord({ word, ink }: { word: string; ink?: Ink }) {
  if (!ink || ink === "none") return <span>{word}</span>;
  return <span className={`status ${ink}`}>{word}</span>;
}

export function Loading({ what }: { what: string }) {
  return (
    <Group gap="sm" py="lg" role="status" aria-live="polite">
      <Loader size="sm" color="gray.6" />
      <Text c="gray.6">Loading {what}</Text>
    </Group>
  );
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof Error ? error.message : String(error);
  return (
    <Alert color="red" variant="light" title="This could not be loaded" my="md">
      <Text size="sm">{message}</Text>
      {retry && (
        <Button size="xs" variant="outline" color="red" mt="sm" onClick={retry}>
          Try again
        </Button>
      )}
    </Alert>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <Text py="md" className="measure">
      {children}
    </Text>
  );
}

export function Quiet({ children }: { children: ReactNode }) {
  return <p className="quiet">{children}</p>;
}
