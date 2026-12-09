import { H1 } from '../components/ui';

export function PlaceProfile(_: { kind: "municipality" | "district" }) {
  return (
    <main className="main">
      <H1 title="Профил" />
    </main>
  );
}
