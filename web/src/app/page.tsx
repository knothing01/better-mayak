"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Spinner } from "@/components/ui";

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/products");
  }, [router]);
  return (
    <div className="flex flex-1 items-center justify-center">
      <Spinner />
    </div>
  );
}
