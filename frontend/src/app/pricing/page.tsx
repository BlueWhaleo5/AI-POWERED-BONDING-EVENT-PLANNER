"use client";

import { useState, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { API_BASE_URL } from "@/lib/api";
import {
  Check, Crown, Zap, Building2, ArrowRight,
  Loader2, AlertCircle, CheckCircle2, Sparkles
} from "lucide-react";
import { Suspense } from "react";

const PLANS = [
  {
    id: "free",
    name: "Free",
    price: "0₫",
    period: "/tháng",
    color: "border-slate-200",
    headerBg: "bg-slate-50",
    badge: null,
    icon: Zap,
    iconColor: "text-slate-500",
    features: [
      "Lưu trữ tối đa 5 kế hoạch",
      "Tạo mới 3 kế hoạch/tháng",
      "1 user",
      "Xuất PDF/Excel (5 lần)",
      "Venue search cơ bản",
      "Vote & RSVP",
    ],
    unavailable: [
      "Không giới hạn kế hoạch",
      "Workspace cộng tác",
      "10 users trong org",
    ],
    cta: "Gói hiện tại",
    ctaDisabled: true,
    stripeAction: null,
  },
  {
    id: "pro",
    name: "Pro",
    price: "50.000₫",
    period: "/tháng",
    color: "border-emerald-400 shadow-xl shadow-emerald-100",
    headerBg: "bg-gradient-to-br from-emerald-500 to-teal-600",
    badge: "Phổ biến nhất",
    icon: Crown,
    iconColor: "text-white",
    features: [
      "Không giới hạn kế hoạch",
      "10 users trong org",
      "Xuất PDF/Excel không giới hạn",
      "Cho kế hoạch tốt hơn",
      "Workspace cộng tác realtime",
      "Hỗ trợ email ưu tiên",
    ],
    unavailable: [],
    cta: "Nâng cấp lên Pro",
    ctaDisabled: false,
    stripeAction: "checkout",
  },
  {
    id: "enterprise",
    name: "Enterprise",
    price: "Liên hệ",
    period: "",
    color: "border-violet-300",
    headerBg: "bg-gradient-to-br from-violet-600 to-purple-700",
    badge: "Cho doanh nghiệp lớn",
    icon: Building2,
    iconColor: "text-white",
    features: [
      "Tất cả tính năng Pro",
      "Unlimited users",
      "SSO / SAML",
      "SLA 99.9% uptime",
      "Hàng đợi xử lý ưu tiên",
      "Dedicated AI instance",
      "On-premise option",
      "Custom contract",
    ],
    unavailable: [],
    cta: "Liên hệ tư vấn",
    ctaDisabled: false,
    stripeAction: "contact",
  },
];

function PricingContent() {
  const { user, isLoading } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [checkoutLoading, setCheckoutLoading] = useState(false);
  const [currentPlan, setCurrentPlan] = useState("free");
  const [subscriptionStatus, setSubscriptionStatus] = useState<string | null>(null);
  const [periodEnd, setPeriodEnd] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [momoAvailable, setMomoAvailable] = useState(false);

  const showSuccess = searchParams.get("success") === "1";
  const showCanceled = searchParams.get("canceled") === "1";
  const momoReturn = searchParams.get("momo_return") === "1";
  const momoResultCode = searchParams.get("resultCode");

  useEffect(() => {
    // "Đang xác nhận" (in-progress), not a completed-tense claim — the
    // Stripe webhook, not this redirect, is the real source of truth for
    // whether Pro actually activated (same reasoning as the MoMo path
    // below). The effect further down confirms via /payments/status and
    // only then shows a definitive success/pending message.
    if (showSuccess) setToast({ type: "ok", text: "Thanh toán thành công! Đang xác nhận nâng cấp gói Pro..." });
    if (showCanceled) setToast({ type: "err", text: "Thanh toán đã bị huỷ. Bạn vẫn đang dùng gói Free" });
  }, [showSuccess, showCanceled]);

  useEffect(() => {
    if (!momoReturn) return;
    // MoMo's redirect is informational only — the IPN call to the backend is
    // the real source of truth for whether Pro actually got activated (it
    // may land slightly after this page loads). resultCode=0 means MoMo
    // itself reports success; we still re-fetch /payments/status right after
    // to reflect the DB's actual state rather than assuming.
    if (momoResultCode === "0") {
      setToast({ type: "ok", text: "Thanh toán MoMo thành công! Đang cập nhật gói Pro..." });
    } else {
      setToast({ type: "err", text: "Thanh toán MoMo chưa hoàn tất hoặc đã bị huỷ." });
    }
  }, [momoReturn, momoResultCode]);

  // Fetch current subscription status. Returns the fetched data so callers
  // that need to react to the *result* (not just refresh the page state)
  // can await it — see the Stripe/MoMo confirmation effects below.
  const fetchStatus = async () => {
    if (!user) return null;
    try {
      const r = await fetch(`${API_BASE_URL}/payments/status`, { credentials: "include" });
      const d = await r.json();
      setCurrentPlan(d.plan ?? "free");
      setSubscriptionStatus(d.subscription_status);
      setPeriodEnd(d.current_period_end);
      setMomoAvailable(!!d.momo_available);
      return d;
    } catch {
      return null;
    }
  };

  useEffect(() => { fetchStatus(); }, [user]);

  // MoMo IPN might land a beat after our own redirect — poll /status briefly.
  useEffect(() => {
    if (!momoReturn || momoResultCode !== "0") return;
    const t = setTimeout(() => { fetchStatus(); }, 2500);
    return () => clearTimeout(t);
  }, [momoReturn, momoResultCode]);

  // Stripe webhook might land a beat after our own redirect too — poll and
  // only claim success once the backend actually confirms plan="pro",
  // instead of trusting the redirect itself (checkout.session.completed
  // could be delayed or fail entirely).
  useEffect(() => {
    if (!showSuccess) return;
    let cancelled = false;
    const t = setTimeout(async () => {
      const d = await fetchStatus();
      if (cancelled) return;
      if (d?.plan === "pro") {
        setToast({ type: "ok", text: "Thanh toán thành công! Tài khoản của bạn đã được nâng cấp lên Pro!" });
      } else {
        setToast({ type: "err", text: "Thanh toán đang được xử lý. Nếu gói Pro chưa kích hoạt sau vài phút, vui lòng liên hệ hỗ trợ." });
      }
    }, 2500);
    return () => { cancelled = true; clearTimeout(t); };
  }, [showSuccess]);

  const handleCheckout = async () => {
    if (!user) { router.push("/login"); return; }
    setCheckoutLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/checkout`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Lỗi tạo checkout session");
      window.location.href = data.checkout_url;
    } catch (e: any) {
      setToast({ type: "err", text: e.message });
      setCheckoutLoading(false);
    }
  };

  const handleMomoCheckout = async () => {
    if (!user) { router.push("/login"); return; }
    setCheckoutLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/momo/checkout`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Lỗi tạo yêu cầu thanh toán MoMo");
      window.location.href = data.pay_url;
    } catch (e: any) {
      setToast({ type: "err", text: e.message });
      setCheckoutLoading(false);
    }
  };

  const handlePortal = async () => {
    setCheckoutLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/portal`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Lỗi mở portal");
      window.location.href = data.portal_url;
    } catch (e: any) {
      setToast({ type: "err", text: e.message });
      setCheckoutLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 to-white">
      {/* Toast */}
      {toast && (
        <div className={`fixed top-4 right-4 z-50 flex items-center gap-3 px-5 py-3.5 rounded-xl shadow-lg text-sm font-medium max-w-sm ${toast.type === "ok" ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
          }`}>
          {toast.type === "ok" ? <CheckCircle2 className="h-5 w-5 flex-shrink-0" /> : <AlertCircle className="h-5 w-5 flex-shrink-0" />}
          <p>{toast.text}</p>
          <button onClick={() => setToast(null)} className="ml-2 opacity-70 hover:opacity-100">✕</button>
        </div>
      )}

      {/* Hero */}
      <div className="text-center pt-16 pb-12 px-4">
        <h1 className="text-4xl md:text-5xl font-extrabold text-slate-900 mb-4">
          Chọn gói phù hợp với bạn
        </h1>
        <p className="text-lg text-slate-500 max-w-xl mx-auto">
          Bắt đầu miễn phí, nâng cấp khi cần!
        </p>

        {/* Current plan badge */}
        {user && currentPlan === "pro" && (
          <div className="mt-6 inline-flex items-center gap-2 bg-emerald-100 text-emerald-800 font-semibold px-5 py-2 rounded-full">
            <Crown className="h-4 w-4" />
            Bạn đang dùng gói Pro
            {periodEnd && (
              <span className="font-normal text-emerald-600">
                · hết hạn {new Date(periodEnd).toLocaleDateString("vi-VN")}
              </span>
            )}
            <button
              onClick={handlePortal}
              className="ml-2 text-sm underline hover:no-underline"
            >
              Quản lý
            </button>
          </div>
        )}
      </div>

      {/* Plans Grid */}
      <div className="max-w-5xl mx-auto px-4 pb-20 grid grid-cols-1 md:grid-cols-3 gap-6 items-start">
        {PLANS.map((plan) => {
          const Icon = plan.icon;
          const isCurrentPlan = currentPlan === plan.id;
          const isProActive = plan.id === "pro" && currentPlan === "pro" && subscriptionStatus === "active";

          return (
            <div
              key={plan.id}
              id={`plan-card-${plan.id}`}
              className={`relative rounded-2xl border-2 overflow-hidden bg-white transition-transform hover:-translate-y-1 ${plan.color}`}
            >
              {/* Badge */}
              {plan.badge && (
                <div className="absolute top-4 right-4">
                  <span className="text-xs font-bold bg-white/20 text-white px-2.5 py-1 rounded-full backdrop-blur-sm">
                    {plan.badge}
                  </span>
                </div>
              )}

              {/* Header */}
              <div className={`${plan.headerBg} p-6`}>
                <Icon className={`h-8 w-8 mb-3 ${plan.iconColor}`} />
                <h2 className={`text-2xl font-extrabold mb-1 ${plan.id === "free" ? "text-slate-800" : "text-white"}`}>
                  {plan.name}
                </h2>
                <div className={`text-3xl font-black ${plan.id === "free" ? "text-slate-700" : "text-white"}`}>
                  {plan.price}
                  <span className={`text-base font-normal ${plan.id === "free" ? "text-slate-500" : "text-white/70"}`}>
                    {plan.period}
                  </span>
                </div>
              </div>

              {/* Features */}
              <div className="p-6 space-y-3">
                {plan.features.map((f) => (
                  <div key={f} className="flex items-start gap-2.5 text-sm text-slate-700">
                    <Check className="h-4 w-4 text-emerald-500 flex-shrink-0 mt-0.5" />
                    <span>{f}</span>
                  </div>
                ))}
                {plan.unavailable.map((f) => (
                  <div key={f} className="flex items-start gap-2.5 text-sm text-slate-400 line-through">
                    <span className="h-4 w-4 flex-shrink-0 text-slate-300 mt-0.5">✕</span>
                    <span>{f}</span>
                  </div>
                ))}
              </div>

              {/* CTA */}
              <div className="px-6 pb-6">
                {isProActive ? (
                  <button
                    onClick={handlePortal}
                    className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl font-semibold text-sm bg-slate-100 text-slate-700 hover:bg-slate-200 transition-colors"
                  >
                    Quản lý gói Pro
                  </button>
                ) : isCurrentPlan ? (
                  <div className="w-full text-center py-2.5 rounded-xl font-semibold text-sm bg-slate-100 text-slate-500">
                    Gói hiện tại
                  </div>
                ) : plan.stripeAction === "checkout" ? (
                  <div className="space-y-2">
                    <button
                      id={`btn-upgrade-${plan.id}`}
                      onClick={handleCheckout}
                      disabled={checkoutLoading}
                      className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl font-semibold text-sm bg-emerald-600 hover:bg-emerald-700 text-white transition-colors disabled:opacity-60"
                    >
                      {checkoutLoading
                        ? <Loader2 className="h-4 w-4 animate-spin" />
                        : <ArrowRight className="h-4 w-4" />
                      }
                      {plan.cta} (Stripe)
                    </button>
                    {momoAvailable && (
                      <button
                        id={`btn-upgrade-momo-${plan.id}`}
                        onClick={handleMomoCheckout}
                        disabled={checkoutLoading}
                        className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl font-semibold text-sm bg-pink-600 hover:bg-pink-700 text-white transition-colors disabled:opacity-60"
                      >
                        {checkoutLoading
                          ? <Loader2 className="h-4 w-4 animate-spin" />
                          : <ArrowRight className="h-4 w-4" />
                        }
                        Thanh toán qua MoMo
                      </button>
                    )}
                    {momoAvailable && (
                      <p className="text-[11px] text-slate-400 text-center leading-snug">
                        MoMo: thanh toán 1 lần/tháng, không tự động gia hạn — hệ thống sẽ nhắc bạn trước khi hết hạn.
                      </p>
                    )}
                  </div>
                ) : plan.stripeAction === "contact" ? (
                  <a
                    href="mailto:support@bondai.vn?subject=Enterprise Inquiry"
                    className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl font-semibold text-sm bg-violet-600 hover:bg-violet-700 text-white transition-colors"
                  >
                    <ArrowRight className="h-4 w-4" />
                    {plan.cta}
                  </a>
                ) : (
                  <div className="w-full text-center py-2.5 rounded-xl font-semibold text-sm bg-slate-100 text-slate-500">
                    {plan.cta}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* FAQ / Guarantee */}
      <div className="max-w-2xl mx-auto px-4 pb-16 text-center">
        <p className="text-slate-500 text-sm">
          Thanh toán an toàn qua Stripe · Hủy bất cứ lúc nào · Hoàn tiền trong 7 ngày nếu không hài lòng
        </p>
      </div>
    </div>
  );
}

export default function PricingPage() {
  return (
    <Suspense fallback={<div className="flex justify-center py-24"><Loader2 className="h-8 w-8 animate-spin text-emerald-500" /></div>}>
      <PricingContent />
    </Suspense>
  );
}
