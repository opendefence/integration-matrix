import { Button } from "@/components/ui/button";
import type { Host, Platform, RemoteGuide, RemoteGuideStep } from "./host";
import { texts } from "./texts";

const asset = (path: string) => import.meta.env.BASE_URL + path;

const desktop: Platform[] = ["windows", "macos", "linux"];
const mobile = ["android", "ios"] satisfies Platform[];

const stores = {
  android: {
    href: "https://play.google.com/store/apps/details?id=io.element.android.x",
    badge: "googleplay",
    alt: "google_play",
  },
  ios: {
    href: "https://apps.apple.com/us/app/element-x-secure-chat-call/id1631335820",
    badge: "apple",
    alt: "app_store",
  },
} as const;

const store = (platform: keyof typeof stores) =>
  function Store({ host }: { host: Host }) {
    const { href, badge, alt } = stores[platform];
    const language = ["fi", "sv"].includes(host.locale) ? host.locale : "en";
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-4 block w-fit"
      >
        <img
          src={asset(`download-buttons/${language}-${badge}.svg`)}
          alt={texts(host)(`onboarding.downloads.${alt}`)}
          className="h-12 w-auto"
        />
      </a>
    );
  };

function Website({ host }: { host: Host }) {
  return (
    <Button asChild className="mt-4">
      <a
        href="https://element.io/download"
        target="_blank"
        rel="noopener noreferrer"
      >
        {texts(host)("onboarding.downloads.open_website")}
      </a>
    </Button>
  );
}

export function guides(host: Host): RemoteGuide[] {
  const t = texts(host);
  const step = (
    id: string,
    key: string,
    image: string,
    platforms?: Platform[],
    content?: RemoteGuideStep["content"],
  ): RemoteGuideStep => ({
    id,
    title: t(`${key}.title`),
    text: t(`${key}.description`),
    image: asset(`assets/${image}`),
    platforms,
    content,
  });
  const intro = "matrix-intro.webp";

  return [
    {
      id: "onboarding",
      kind: "onboarding",
      title: t("onboarding.title"),
      // The host shows the steps of the chosen platform
      steps: [
        step(
          "desktop-intro",
          "onboarding.steps.desktop-intro",
          intro,
          desktop,
          Website,
        ),
        ...mobile.map((item) =>
          step(
            `${item}-intro`,
            "onboarding.steps.mobile-intro",
            intro,
            [item],
            store(item),
          ),
        ),
        step("setup", "onboarding.steps.setup", "matrix-credentials.webp"),
        ...([1, 2, 3, 4, 5] as const).map((n) =>
          step(
            `desktop-step-${n}`,
            `onboarding.steps.desktop-step-${n}`,
            `element-download-${n}.webp`,
            desktop,
          ),
        ),
        ...([1, 2, 3, 4, 5, 6, 7] as const).map((n) =>
          step(
            `mobile-step-${n}`,
            `onboarding.steps.mobile-step-${n}`,
            `elementx/elementx${n}.webp`,
            mobile,
          ),
        ),
      ],
    },
    {
      id: "messaging",
      kind: "feature",
      title: t("featureguides.messaging.title"),
      steps: [
        step(
          "messaging-intro",
          "featureguides.messaging.steps.intro",
          "matrix-intro.webp",
        ),
        ...(["space", "rooms", "calls", "meetings"] as const).map((key, i) =>
          step(
            `messaging-${key}`,
            `featureguides.messaging.steps.${key}`,
            `features/messaging/messaging-${i + 2}.png`,
          ),
        ),
      ],
    },
    {
      id: "unit",
      kind: "feature",
      title: t("featureguides.unit.title"),
      // No federation step: this server does not federate
      steps: [
        step(
          "unit-setup",
          "featureguides.unit.steps.setup",
          "matrix-intro.webp",
        ),
        step(
          "unit-rooms",
          "featureguides.unit.steps.rooms",
          "features/unit/unit-1.png",
        ),
        ...(
          ["command", "friendly", "recon", "guard", "others", "users"] as const
        ).map((key, i) =>
          step(
            `unit-${key}`,
            `featureguides.unit.steps.${key}`,
            `features/unit/unit-${i + 1}.png`,
          ),
        ),
      ],
    },
  ];
}
