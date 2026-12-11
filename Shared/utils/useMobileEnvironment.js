import { useEffect, useState } from "react";
import { getMobileEnvironment } from "./mobileEnvironment";

export default function useMobileEnvironment() {
  const [environment, setEnvironment] = useState(getMobileEnvironment);

  useEffect(() => {
    const standalone = window.matchMedia("(display-mode: standalone)");
    let installed = false;
    const update = () => {
      const next = getMobileEnvironment();
      setEnvironment(installed ? { ...next, isStandalone: true, isIPhoneSafariBrowser: false } : next);
    };
    const onInstalled = () => {
      installed = true;
      update();
    };
    window.addEventListener("resize", update);
    window.addEventListener("pageshow", update);
    window.addEventListener("appinstalled", onInstalled);
    standalone.addEventListener("change", update);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("pageshow", update);
      window.removeEventListener("appinstalled", onInstalled);
      standalone.removeEventListener("change", update);
    };
  }, []);

  return environment;
}
