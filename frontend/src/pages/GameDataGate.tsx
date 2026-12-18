import type { ReactNode } from "react";
import { useGameData } from "../api";
import { setGameData } from "../display";
import { ErrorBox, Loading } from "../ui";

/** Loads species/passive names once, before any page renders labels. */
export function GameDataGate({ children }: { children: ReactNode }) {
  const { data, error, isLoading } = useGameData();
  if (isLoading) return <Loading what="game data" />;
  if (error) return <ErrorBox error={error} />;
  if (data) setGameData(data);
  return <>{children}</>;
}
