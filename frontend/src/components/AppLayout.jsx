import { useEffect, useRef, useState } from "react";
import { visibleScreens } from "../lib/routes";
import { readStored, writeStored } from "../lib/state";
import Dialog from "./Dialog";
import ScreenLink from "./ScreenLink";
import { Brand, Icon } from "./Ui";

const collapseKey = "saathi_navigation_collapsed";

function NavigationLinks({ items, route, navigate, compact = false }) {
  return items.map(item => <ScreenLink key={item.id} to={item.id} navigate={navigate} className="app-nav-link"
    aria-current={item.id === route ? "page" : undefined} aria-label={item.label} title={item.label}>
    <span className="app-nav-icon"><Icon name={item.icon} size={20}/></span>
    <span className="app-nav-label">{compact ? item.mobile : item.label}</span>
  </ScreenLink>);
}

export default function AppLayout({ route, navigate, mobile, chatOpen, children }) {
  const [collapsed, setCollapsed] = useState(() => readStored(collapseKey, false) === true);
  const [moreOpen, setMoreOpen] = useState(false);
  const screenRef = useRef(null);
  const previousRoute = useRef(route);
  const screens = visibleScreens();
  const primaryScreens = screens.filter(screen => screen.mobile);
  const moreScreens = screens.filter(screen => !screen.mobile);
  const active = screens.find(screen => screen.id === route);

  useEffect(() => {
    document.title = `${active.label} | JoySide AI`;
    return () => { document.title = "JoySide AI"; };
  }, [active]);

  useEffect(() => {
    setMoreOpen(false);
    if (previousRoute.current !== route) {
      const target = screenRef.current?.querySelector(".screen-page") ?? screenRef.current;
      target?.focus({ preventScroll: true });
    }
    previousRoute.current = route;
  }, [route, mobile]);

  function toggleSidebar() {
    setCollapsed(!collapsed);
    writeStored(collapseKey, !collapsed);
  }

  function navigateFromMore(to) {
    setMoreOpen(false);
    navigate(to);
  }

  return <div className={`app-frame${collapsed ? " app-frame-collapsed" : ""}${chatOpen ? " app-frame-chat-open" : ""}`}>
    {!mobile && <aside className="app-rail">
      <div className="app-rail-header">
        <ScreenLink className="app-brand" to="home" navigate={navigate} aria-label="JoySide AI home"><Brand/></ScreenLink>
        <button className="icon-button app-rail-toggle" onClick={toggleSidebar} aria-controls="app-navigation" aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} title={collapsed ? "Expand navigation" : "Collapse navigation"}>
          <Icon name={collapsed ? "panel-open" : "panel-close"} size={18}/>
        </button>
      </div>
      <nav id="app-navigation" className="app-rail-links" aria-label="Main navigation">
        <NavigationLinks items={screens} route={route} navigate={navigate}/>
      </nav>
    </aside>}
    <div key={route} ref={screenRef} className="app-screen" tabIndex={-1}>{children}</div>
    {mobile && !chatOpen && <nav className="app-tab-bar" aria-label="Main navigation">
      <NavigationLinks items={primaryScreens} route={route} navigate={navigate} compact/>
      <button className="app-nav-link" aria-haspopup="dialog" aria-expanded={moreOpen}
        data-active={moreScreens.some(screen => screen.id === route) || moreOpen ? "true" : undefined} onClick={() => setMoreOpen(true)}>
        <span className="app-nav-icon"><Icon name="more" size={20}/></span><span className="app-nav-label">More</span>
      </button>
    </nav>}
    {mobile && moreOpen && !chatOpen && <Dialog title="More" className="more-dialog" onClose={() => setMoreOpen(false)}>
      <nav aria-label="More screens" className="more-links">
        <NavigationLinks items={moreScreens} route={route} navigate={navigateFromMore}/>
      </nav>
    </Dialog>}
  </div>;
}
