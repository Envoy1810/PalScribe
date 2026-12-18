import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import "./index.css";
import { WorldLayout } from "./pages/WorldLayout";
import { WorldsPage } from "./pages/WorldsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { PalsPage } from "./pages/PalsPage";
import { PlayerPage } from "./pages/PlayerPage";
import { BreedingPage } from "./pages/BreedingPage";
import { GameDataGate } from "./pages/GameDataGate";
import { EggsPage } from "./pages/EggsPage";
import { HistoryPage } from "./pages/HistoryPage";
import { ChainsPage } from "./pages/ChainsPage";
import { PlayersPage } from "./pages/PlayersPage";
import { DexPage } from "./pages/DexPage";
import { DexEntryPage } from "./pages/DexEntryPage";
import { WikiPage } from "./pages/WikiPage";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

const router = createBrowserRouter([
  { path: "/", element: <WorldsPage /> },
  {
    path: "/w/:worldId",
    element: <WorldLayout />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "pals", element: <PalsPage /> },
      { path: "players", element: <PlayersPage /> },
      { path: "players/:uid", element: <PlayerPage /> },
      { path: "breeding", element: <BreedingPage /> },
      { path: "chains", element: <ChainsPage /> },
      { path: "eggs", element: <EggsPage /> },
      { path: "dex", element: <DexPage /> },
      { path: "dex/:code", element: <DexEntryPage /> },
      { path: "wiki", element: <WikiPage /> },
      { path: "history", element: <HistoryPage /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <GameDataGate>
        <RouterProvider router={router} />
      </GameDataGate>
    </QueryClientProvider>
  </StrictMode>,
);
