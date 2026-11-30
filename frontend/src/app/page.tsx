import { brand } from "@/config/brand";
import { HomeNav } from "@/features/auth/HomeNav";
import { ProductPreview } from "@/features/home/ProductPreview";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-10 px-5 py-20">
      <header>
        <p className="flex items-center gap-2 text-sm font-medium text-muted">
          <span aria-hidden="true" className="size-2.5 rounded-[3px] bg-accent" />
          Beta
        </p>
        <h1 className="mt-4 text-4xl font-semibold tracking-tight">{brand.name}</h1>
        <p className="mt-3 text-xl">{brand.tagline}</p>
        <p className="mt-4 text-base text-muted">{brand.description}</p>
      </header>
      <HomeNav />
      <ProductPreview />
    </main>
  );
}
