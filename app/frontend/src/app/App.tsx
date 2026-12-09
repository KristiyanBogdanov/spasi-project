import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Route, Routes } from 'react-router';
import { MapScreen } from '../screens/MapScreen';
import { NotFound } from '../screens/NotFound';
import { PlaceProfile } from '../screens/PlaceProfile';
import { SportProfile } from '../screens/SportProfile';
import { SportsScreen } from '../screens/SportsScreen';
import { TrendsScreen } from '../screens/TrendsScreen';
import { Layout } from './Layout';

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5 * 60 * 1000, retry: 1, refetchOnWindowFocus: false } },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<MapScreen />} />
            <Route path="/obshtina/:code" element={<PlaceProfile kind="municipality" />} />
            <Route path="/oblast/:code" element={<PlaceProfile kind="district" />} />
            <Route path="/sportove" element={<SportsScreen />} />
            <Route path="/sport/:slug" element={<SportProfile />} />
            <Route path="/dinamika" element={<TrendsScreen />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
