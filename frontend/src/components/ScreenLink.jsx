import { screenHref } from "../lib/routes";

export default function ScreenLink({ to, search, navigate, children, ...props }) {
  function follow(event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(to, { search });
  }

  return <a {...props} href={screenHref(to, search)} onClick={follow}>{children}</a>;
}
