import type { ReactElement } from "react";
import { Link as RouterLink } from "react-router-dom";
import { AppBar, Box, Button, Card, CardContent, Chip, Container, IconButton, Stack, Toolbar, Tooltip, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import ShieldIcon from "@mui/icons-material/Shield";
import DirectionsCarIcon from "@mui/icons-material/DirectionsCar";
import FavoriteIcon from "@mui/icons-material/Favorite";
import HomeIcon from "@mui/icons-material/Home";
import FlightIcon from "@mui/icons-material/Flight";
import PetsIcon from "@mui/icons-material/Pets";
import SecurityIcon from "@mui/icons-material/Security";
import SmartphoneIcon from "@mui/icons-material/Smartphone";
import StorefrontIcon from "@mui/icons-material/Storefront";
import SmartToyIcon from "@mui/icons-material/SmartToy";
import BoltIcon from "@mui/icons-material/Bolt";
import DescriptionIcon from "@mui/icons-material/Description";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import { useGetQuery } from "../../api/api";
import { useColorMode } from "../../app/colorMode";

const LINE_ICON: Record<string, ReactElement> = {
  MOTOR: <DirectionsCarIcon />, HEALTH: <FavoriteIcon />, LIFE: <FavoriteIcon />, PERSONAL_ACCIDENT: <SecurityIcon />, HOME: <HomeIcon />,
  TRAVEL: <FlightIcon />, CYBER: <SecurityIcon />, PET: <PetsIcon />, GADGET: <SmartphoneIcon />, COMMERCIAL: <StorefrontIcon />,
};

export default function LandingPage() {
  const { data } = useGetQuery("/v1/products");
  const { mode, toggle } = useColorMode();
  const lines = Array.from(new Set<string>((data ?? []).map((p: any) => p.line)));
  return (
    <Box>
      <AppBar position="sticky" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: "divider" }}>
        <Toolbar>
          <ShieldIcon color="primary" sx={{ mr: 1 }} />
          <Typography variant="h6" fontWeight={800} sx={{ flexGrow: 1 }}>InsuraSafe</Typography>
          <Tooltip title="Toggle dark mode"><IconButton onClick={toggle} aria-label="Toggle dark mode">{mode === "dark" ? <LightModeIcon /> : <DarkModeIcon />}</IconButton></Tooltip>
          <Button component={RouterLink} to="/login" sx={{ ml: 1 }}>Sign in</Button>
          <Button component={RouterLink} to="/register" variant="contained" sx={{ ml: 1 }}>Get started</Button>
        </Toolbar>
      </AppBar>
      <Box sx={{ py: { xs: 8, md: 12 }, background: (t) => t.palette.mode === "dark" ? "linear-gradient(160deg,#0B1220,#14254A)" : "linear-gradient(160deg,#EEF3FF,#F6F8FB 70%)" }}>
        <Container maxWidth="lg">
          <Grid container spacing={6} alignItems="center">
            <Grid size={{ xs: 12, md: 7 }}>
              <Chip label="19 plans · instant quotes · AI help with sources" color="primary" variant="outlined" sx={{ mb: 2 }} />
              <Typography variant="h3" component="h1">Insurance that explains itself.</Typography>
              <Typography variant="h6" color="text.secondary" sx={{ mt: 2, fontWeight: 400 }}>
                Compare plans, see exactly how your premium is calculated, buy in minutes and track claims in real time.
                Our assistant answers from your own policy documents — and shows you where it found the answer.
              </Typography>
              <Stack direction="row" spacing={2} sx={{ mt: 4 }}>
                <Button size="large" variant="contained" component={RouterLink} to="/register">Get a quote</Button>
                <Button size="large" variant="outlined" component={RouterLink} to="/login">I'm a customer</Button>
              </Stack>
            </Grid>
            <Grid size={{ xs: 12, md: 5 }}>
              <Stack spacing={2}>
                {[{ icon: <BoltIcon color="primary" />, t: "Instant, itemised quotes", d: "Every loading, discount and tax shown line by line." },
                  { icon: <DescriptionIcon color="primary" />, t: "Versioned documents", d: "Schedules, receipts and letters — always the right version." },
                  { icon: <SmartToyIcon color="primary" />, t: "AI assistant with citations", d: "Ask about cover or claims; every answer links to its source." }].map((f) => (
                  <Card key={f.t} variant="outlined"><CardContent><Stack direction="row" spacing={2}>{f.icon}<Box>
                    <Typography fontWeight={700}>{f.t}</Typography><Typography variant="body2" color="text.secondary">{f.d}</Typography></Box></Stack></CardContent></Card>
                ))}
              </Stack>
            </Grid>
          </Grid>
        </Container>
      </Box>
      <Container maxWidth="lg" sx={{ py: 8 }}>
        <Typography variant="h4" component="h2" sx={{ mb: 3 }}>What we cover</Typography>
        <Grid container spacing={2}>
          {lines.map((l) => {
            const items = (data ?? []).filter((p: any) => p.line === l);
            return (
              <Grid key={l} size={{ xs: 12, sm: 6, md: 4 }}>
                <Card variant="outlined" sx={{ height: "100%" }}>
                  <CardContent>
                    <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>{LINE_ICON[l]}<Typography fontWeight={700}>{l.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase())}</Typography></Stack>
                    {items.map((p: any) => <Typography key={p.code} variant="body2" color="text.secondary">• {p.name}</Typography>)}
                  </CardContent>
                </Card>
              </Grid>
            );
          })}
        </Grid>
      </Container>
      <Box component="footer" sx={{ py: 4, borderTop: 1, borderColor: "divider", textAlign: "center" }}>
        <Typography variant="caption" color="text.secondary">InsuraSafe demo platform · decisions on policies and claims are made by our team, not by AI.</Typography>
      </Box>
    </Box>
  );
}
