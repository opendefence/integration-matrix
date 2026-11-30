import { Copy } from "lucide-react";
import { toast } from "sonner";
import "./remote.css";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Toaster } from "@/components/ui/sonner";
import type { Host } from "./host";
import { texts } from "./texts";

export default function Remote({ host }: { host: Host }) {
  const t = texts(host);
  // The server name is the deployment domain
  const address = `https://${host.domain}`;

  const copy = async () => {
    await navigator.clipboard.writeText(address);
    toast.success(t("common.copied"));
  };

  return (
    <div className="mx-auto w-full max-w-xl space-y-2 p-6">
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
      <Toaster position="top-center" richColors />
    </div>
  );
}
