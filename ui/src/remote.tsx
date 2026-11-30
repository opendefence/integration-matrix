import { Copy, Info, MessageSquare, Users } from "lucide-react";
import type { ReactNode } from "react";
import { toast } from "sonner";
import "./remote.css";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Toaster } from "@/components/ui/sonner";
import type { Host } from "./host";
import { texts } from "./texts";

export { guides } from "./guides";

export default function Remote({ host }: { host: Host }) {
  const t = texts(host);
  // The server name is the deployment domain
  const address = `https://${host.domain}`;

  const copy = async () => {
    await navigator.clipboard.writeText(address);
    toast.success(t("common.copied"));
  };

  const guide = (id: string, icon: ReactNode, label: string) => (
    <Button
      variant="outline"
      className="h-auto cursor-pointer justify-start gap-3 p-4 text-left whitespace-normal"
      onClick={() => host.guides.open(id)}
    >
      {icon}
      <span className="leading-snug">{label}</span>
    </Button>
  );

  return (
    <div className="mx-auto w-full max-w-xl space-y-6 p-6">
      <div className="space-y-2">
        <h1 className="text-xl font-bold">Matrix</h1>
        <p className="text-sm text-muted-foreground">
          {t("homepage.description")}
        </p>
        <div className="mt-2 flex flex-col gap-2 md:flex-row">
          <Input
            readOnly
            value={address}
            aria-label={t("homepage.label")}
            className="bg-secondary/30 font-mono"
          />
          <Button className="shrink-0 cursor-pointer" onClick={copy}>
            {t("homepage.copyButton")}
            <Copy />
          </Button>
        </div>
      </div>

      <div className="space-y-3">
        <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">
          {t("featureguides.title")}
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {guide(
            "messaging",
            <MessageSquare className="size-5 text-primary" />,
            t("featureguides.messaging.button"),
          )}
          {guide(
            "unit",
            <Users className="size-5 text-primary" />,
            t("featureguides.unit.button"),
          )}
        </div>
      </div>

      <Button
        size="icon-lg"
        aria-label={t("onboarding.review")}
        className="fixed right-6 bottom-6 cursor-pointer rounded-full shadow-xl"
        onClick={() => host.guides.open("onboarding")}
      >
        <Info className="size-6" />
      </Button>

      <Toaster position="top-center" richColors />
    </div>
  );
}
