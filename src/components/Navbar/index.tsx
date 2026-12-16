import { NavLink } from "react-router-dom";
import { useAuth } from "../../stores/Platform";

const links = [
  { to: "/", label: "首页", end: true },
  { to: "/reconstruction", label: "三维重建", end: false },
  { to: "/studio", label: "智能体重建", end: false },
  { to: "/shape-space", label: "器型图谱", end: false },
  { to: "/library", label: "文物库", end: false },
  { to: "/shape-learning", label: "形制练习", end: false },
];

const mobileLinks = [
  { to: "/", label: "首页", end: true },
  { to: "/reconstruction", label: "重建", end: false },
  { to: "/shape-space", label: "图谱", end: false },
  { to: "/library", label: "文物库", end: false },
  { to: "/shape-learning", label: "练习", end: false },
];

export function Navbar() {
  const { user } = useAuth();
  return (
    <>
      <header className="app-header sticky top-0 z-50 border-b border-ink/10 bg-ivory/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6 lg:min-h-16 lg:h-auto lg:py-3">
          <NavLink to="/" className="group flex items-center gap-3">
            <span className="font-display text-lg font-semibold tracking-wide text-ink sm:text-xl">
              器见千年
            </span>
            <span className="hidden text-xs tracking-[0.2em] text-ink-soft sm:inline">
              陶瓷形制学习
            </span>
          </NavLink>

          <nav className="hidden items-center gap-5 lg:flex lg:flex-wrap">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end={l.end}
                className={({ isActive }) =>
                  "relative shrink-0 whitespace-nowrap py-1 text-sm tracking-[0.1em] transition-colors " +
                  (isActive ? "text-gold" : "text-ink-soft hover:text-ink")
                }
              >
                {({ isActive }) => (
                  <>
                    {l.label}
                    <span
                      className={
                        "absolute -bottom-0.5 left-1/2 h-px -translate-x-1/2 bg-gold transition-all " +
                        (isActive ? "w-full" : "w-0")
                      }
                    />
                  </>
                )}
              </NavLink>
            ))}
            <NavLink
              to="/auth"
              className="shrink-0 whitespace-nowrap text-sm text-gold"
            >
              {user?.username ?? "登录"}
            </NavLink>
          </nav>
          <NavLink
            to="/auth"
            className="max-w-28 truncate rounded-full border border-gold/35 px-3 py-1.5 text-xs text-gold lg:hidden"
          >
            {user?.username ?? "登录"}
          </NavLink>
        </div>
      </header>
      <nav className="mobile-bottom-nav lg:hidden" aria-label="手机端主导航">
        {mobileLinks.map((link) => (
          <NavLink
            key={link.to}
            to={link.to}
            end={link.end}
            className={({ isActive }) =>
              "mobile-bottom-link " + (isActive ? "is-active" : "")
            }
          >
            <span className="mobile-bottom-dot" />
<span>{link.label}</span>
          </NavLink>
        ))}
      </nav>
    </>
  );
}

export default Navbar;
