import { createInstance } from "i18next";
import type { Host } from "./host";
import en from "./locales/en.json";
import fi from "./locales/fi.json";
import sv from "./locales/sv.json";

// Our own instance: the host shares React only
const i18n = createInstance();
void i18n.init({
  resources: {
    en: { translation: en },
    fi: { translation: fi },
    sv: { translation: sv },
  },
  fallbackLng: "en",
});

export const texts = (host: Host) => i18n.getFixedT(host.locale);
