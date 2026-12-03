import { useState, type ReactNode } from "react";
import { Link as RouterLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  AppBar, Badge, Box, Drawer, IconButton, List, ListItemButton, ListItemIcon, ListItemText, ListSubheader, Menu, MenuItem,
  Toolbar, Tooltip, Typography, useMediaQuery,
} from "@mui/material";
import { useTheme } from "@mui/material/styles";
import MenuIcon from "@mui/icons-material/Menu";
import NotificationsIcon from "@mui/icons-material/NotificationsNone";
import ShieldIcon from "@mui/icons-material/Shield";
import DashboardIcon from "@mui/icons-material/SpaceDashboard";
import StorefrontIcon from "@mui/icons-material/Storefront";
import RequestQuoteIcon from "@mui/icons-material/RequestQuote";
import PolicyIcon from "@mui/icons-material/Policy";
import PaymentsIcon from "@mui/icons-material/Payments";
import ReportProblemIcon from "@mui/icons-material/ReportProblem";
import FolderIcon from "@mui/icons-material/Folder";
import SmartToyIcon from "@mui/icons-material/SmartToy";
import SearchIcon from "@mui/icons-material/Search";
import PersonIcon from "@mui/icons-material/Person";
import FactCheckIcon from "@mui/icons-material/FactCheck";
import GavelIcon from "@mui/icons-material/Gavel";
import TuneIcon from "@mui/icons-material/Tune";
import GroupIcon from "@mui/icons-material/Group";
import InsightsIcon from "@mui/icons-material/Insights";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import MailIcon from "@mui/icons-material/Mail";
import DescriptionIcon from "@mui/icons-material/Description";
import CompareArrowsIcon from "@mui/icons-material/CompareArrows";
import RuleIcon from "@mui/icons-material/Rule";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import { useColorMode } from "../app/colorMode";
import { api, clearSession, hasRole, isStaff, useGetQuery, useMutateMutation } from "../api/api";
import { useAppDispatch, useAppSelector } from "../app/store";

interface NavItem { to: string; label: string; icon: ReactNode; roles?: string[] }
const CUSTOMER_NAV: NavItem[] = [
  { to: "/app", label: "Overview", icon: <DashboardIcon /> },
  { to: "/app/products", label: "Products & quotes", icon: <StorefrontIcon /> },
  { to: "/app/quotes", label: "My quotes", icon: <RequestQuoteIcon /> },
  { to: "/app/compare", label: "Compare plans", icon: <CompareArrowsIcon /> },
  { to: "/app/policies", label: "My policies", icon: <PolicyIcon /> },
  { to: "/app/payments", label: "Payments", icon: <PaymentsIcon /> },
  { to: "/app/claims", label: "Claims", icon: <ReportProblemIcon /> },
  { to: "/app/documents", label: "Documents", icon: <FolderIcon /> },
  { to: "/app/assistant", label: "AI assistant", icon: <SmartToyIcon /> },
  { to: "/app/search", label: "Search", icon: <SearchIcon /> },
  { to: "/app/notifications", label: "Notifications", icon: <NotificationsIcon /> },
  { to: "/app/profile", label: "Profile & KYC", icon: <PersonIcon /> },
];
const ADMIN_NAV: NavItem[] = [
  { to: "/admin", label: "Dashboard", icon: <DashboardIcon /> },
  { to: "/admin/approvals", label: "Approvals", icon: <FactCheckIcon /> },
  { to: "/admin/policies", label: "Policies", icon: <PolicyIcon />, roles: ["UNDERWRITER", "ADMIN", "SUPPORT", "FINANCE"] },
  { to: "/admin/claims", label: "Claims desk", icon: <GavelIcon />, roles: ["CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "ADMIN", "FINANCE"] },
  { to: "/admin/rulesets", label: "Premium rules", icon: <TuneIcon />, roles: ["PRICING_ANALYST", "ACTUARY", "ADMIN"] },
  { to: "/admin/risk-rules", label: "Risk rules", icon: <RuleIcon />, roles: ["UNDERWRITER", "PRICING_ANALYST", "ACTUARY", "ADMIN"] },
  { to: "/admin/users", label: "Users", icon: <GroupIcon />, roles: ["ADMIN", "SUPER_ADMIN", "SUPPORT"] },
  { to: "/admin/documents", label: "Documents & RAG", icon: <DescriptionIcon />, roles: ["ADMIN", "COMPLIANCE", "AI_OWNER", "SUPPORT"] },
  { to: "/admin/notifications", label: "Notifications", icon: <MailIcon />, roles: ["ADMIN", "MARKETING", "SUPPORT"] },
  { to: "/admin/analytics", label: "Reports & analytics", icon: <InsightsIcon />, roles: ["ANALYST", "FINANCE", "COMPLIANCE", "ADMIN", "SUPER_ADMIN"] },
  { to: "/admin/audit", label: "Audit log", icon: <VerifiedUserIcon />, roles: ["AUDITOR", "COMPLIANCE"] },
  { to: "/admin/assistant", label: "AI assistant", icon: <SmartToyIcon /> },
];
const WIDTH = 248;

export default function Layout({ area }: { area: "customer" | "admin" }) {
  const user = useAppSelector((s) => s.auth.user);
  const theme = useTheme();
  const desktop = useMediaQuery(theme.breakpoints.up("md"));
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const loc = useLocation();
  const nav = useNavigate();
  const dispatch = useAppDispatch();
  const { data: notes } = useGetQuery("/v1/notifications?limit=8", { pollingInterval: 30000 });
  const { mode, toggle } = useColorMode();
  const [mutate] = useMutateMutation();
  const items = (area === "admin" ? ADMIN_NAV : CUSTOMER_NAV).filter((i) => !i.roles || hasRole(user, ...i.roles));

  const logout = async () => {
    await mutate({ url: "/v1/auth/logout" }).catch(() => undefined);
    dispatch(clearSession());
    dispatch(api.util.resetApiState());
    nav("/login");
  };

  const drawer = (
    <Box role="navigation" aria-label="Main">
      <Toolbar />
      <List subheader={<ListSubheader>{area === "admin" ? "Back office" : "My insurance"}</ListSubheader>}>
        {items.map((i) => (
          <ListItemButton key={i.to} component={RouterLink} to={i.to} selected={i.to === loc.pathname || (i.to.split("/").length > 2 && loc.pathname.startsWith(i.to))} onClick={() => setOpen(false)}>
            <ListItemIcon sx={{ minWidth: 38 }}>{i.icon}</ListItemIcon>
            <ListItemText primary={i.label} />
          </ListItemButton>
        ))}
      </List>
    </Box>
  );

  return (
    <Box sx={{ display: "flex" }}>
      <AppBar position="fixed" color="inherit" sx={{ zIndex: (t) => t.zIndex.drawer + 1, borderBottom: 1, borderColor: "divider" }}>
        <Toolbar>
          {!desktop && <IconButton edge="start" aria-label="Open menu" onClick={() => setOpen(true)}><MenuIcon /></IconButton>}
          <ShieldIcon color="primary" sx={{ mr: 1 }} />
          <Typography variant="h6" fontWeight={800} sx={{ width: desktop ? 200 : "auto" }}>InsuraSafe</Typography>
          <Typography sx={{ flexGrow: 1, ml: 2, display: { xs: "none", sm: "block" } }} color="text.secondary">
            {area === "admin" ? "Admin console" : `Welcome${user?.first_name ? `, ${user.first_name}` : ""}`}
          </Typography>
          <Tooltip title={mode === "dark" ? "Light mode" : "Dark mode"}>
            <IconButton aria-label="Toggle dark mode" onClick={toggle}>{mode === "dark" ? <LightModeIcon /> : <DarkModeIcon />}</IconButton>
          </Tooltip>
          <Tooltip title="Notifications">
            <IconButton aria-label="Notifications" onClick={(e) => setAnchor(e.currentTarget)}>
              <Badge badgeContent={notes?.unread_count ?? 0} color="error"><NotificationsIcon /></Badge>
            </IconButton>
          </Tooltip>
          <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} slotProps={{ paper: { sx: { width: 360 } } }}>
            {(notes?.items ?? []).length === 0 && <MenuItem disabled>No notifications</MenuItem>}
            {(notes?.items ?? []).map((n: any) => (
              <MenuItem key={n.id} onClick={() => { mutate({ url: `/v1/notifications/${n.id}/read` }); setAnchor(null); if (n.link) nav(n.link); }} sx={{ whiteSpace: "normal", alignItems: "flex-start", flexDirection: "column" }}>
                <Typography fontWeight={n.read ? 400 : 700} variant="body2">{n.title}</Typography>
                <Typography variant="caption" color="text.secondary">{n.body}</Typography>
              </MenuItem>
            ))}
          </Menu>
          <IconButton aria-label="Account" onClick={(e) => setMenu(e.currentTarget)}><PersonIcon /></IconButton>
          <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
            <MenuItem disabled>{user?.email}</MenuItem>
            {isStaff(user) && area === "customer" && <MenuItem onClick={() => nav("/admin")}>Admin console</MenuItem>}
            {hasRole(user, "CUSTOMER") && area === "admin" && <MenuItem onClick={() => nav("/app")}>Customer portal</MenuItem>}
            <MenuItem onClick={logout}>Sign out</MenuItem>
          </Menu>
        </Toolbar>
      </AppBar>
      <Drawer variant={desktop ? "permanent" : "temporary"} open={desktop || open} onClose={() => setOpen(false)}
        sx={{ width: WIDTH, flexShrink: 0, "& .MuiDrawer-paper": { width: WIDTH, boxSizing: "border-box" } }}>
        {drawer}
      </Drawer>
      <Box component="main" sx={{ flexGrow: 1, p: { xs: 2, md: 4 }, mt: 8, minWidth: 0 }}>
        <Outlet />
      </Box>
    </Box>
  );
}
