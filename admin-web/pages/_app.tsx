import type { AppProps } from "next/app";
import "@/styles/globals.css";
import { LanguageProvider } from "@/lib/language-context";

export default function App({ Component, pageProps }: AppProps) {
  return (
    <LanguageProvider>
      <div className="font-sans min-h-screen antialiased text-[#102737]">
        <Component {...pageProps} />
      </div>
    </LanguageProvider>
  );
}
