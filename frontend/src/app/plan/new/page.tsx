"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { getMyFavorites } from "@/lib/api"
import { Sparkles, Loader2, Crown, Heart } from "lucide-react"
import Link from "next/link"
import { useAuth } from "@/lib/auth-context"

export default function NewPlanPage() {
  const router = useRouter()
  const { user, isLoading } = useAuth()
  const [loading, setLoading] = useState(false)
  const [freeLimitHit, setFreeLimitHit] = useState(false)
  const [budgetType, setBudgetType] = useState<"total" | "per_person">("total")
  const [formData, setFormData] = useState({
    budget: "",
    pax: "",
    duration: "1",
    location: "",
    requirements: ""
  })
  const [favorites, setFavorites] = useState<any[]>([])

  useEffect(() => {
    if (user) {
      getMyFavorites().then(setFavorites).catch(() => {})
    }
  }, [user])

  const appendFavoriteToRequirements = (venueName: string) => {
    setFormData(prev => ({
      ...prev,
      requirements: prev.requirements 
        ? `${prev.requirements}. Ưu tiên địa điểm: ${venueName}`
        : `Ưu tiên địa điểm: ${venueName}`
    }))
  }

  function parseBudget(budgetStr: string, budgetType: string, pax: number): number {
    // Extract numbers and dots
    let numStr = budgetStr.replace(/[^0-9.]/g, '');
    let val = parseFloat(numStr) || 0;
    
    // Handle abbreviations
    const lowerStr = budgetStr.toLowerCase();
    if (lowerStr.includes('k')) {
      val *= 1000;
    } else if (lowerStr.includes('m') || lowerStr.includes('tr')) {
      val *= 1000000;
    }
    
    // Heuristic: if value is too small to be real VND (e.g., 500 instead of 500000), multiply by 1000
    if (val > 0 && val < 100000) {
      val *= 1000;
    }

    // Multiply by pax if budget is per person
    if (budgetType === "per_person") {
      val = val * Math.max(1, pax);
    }
    
    return val;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!user) { router.push("/login"); return }
    setLoading(true)
    setFreeLimitHit(false)
    
    try {
      const { generateProposal } = await import("@/lib/api")
      
      const teamSize = parseInt(formData.pax) || 1;
      const budgetTotal = parseBudget(formData.budget, budgetType, teamSize);

      if (teamSize > 10000) {
        alert("Số lượng người tham gia không được vượt quá 10.000 người. Vui lòng kiểm tra lại.");
        setLoading(false);
        return;
      }

      const budgetPerPerson = budgetTotal / teamSize;
      if (budgetPerPerson < 500000) {
        alert("Ngân sách mỗi người tối thiểu phải từ 500.000 VNĐ. Vui lòng kiểm tra lại.");
        setLoading(false);
        return;
      }

      const inputMatrix = {
        budget_total: budgetTotal,
        team_size: teamSize,
        duration_days: parseInt(formData.duration) || 1,
        city: formData.location || "Ho Chi Minh City",
        objectives: ["Gắn kết đội ngũ"], // Default objective
        soft_requirements: formData.requirements
      }

      const data = await generateProposal(inputMatrix)
      if (data && data.id) {
        router.push(`/plan/draft?id=${data.id}`)
      } else {
        alert("Failed to generate plan.")
        setLoading(false)
      }
    } catch (err: any) {
      console.error(err)
      if (err.message?.includes("FREE_PLAN_LIMIT")) {
        setFreeLimitHit(true)
      } else {
        alert(err.message || "Error generating plan.")
      }
      setLoading(false)
    }
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value })
  }

  return (
    <div className="container max-w-2xl mx-auto py-12 px-4 md:px-6">
      <Card className="shadow-lg border-t-4 border-t-primary">
        <CardHeader className="space-y-1">
          <div className="flex items-center gap-2 mb-2">
            <Sparkles className="h-5 w-5 text-primary" />
            <span className="font-semibold text-primary">Công cụ tạo kế hoạch</span>
          </div>
          <CardTitle className="text-2xl font-bold">Tạo Kế Hoạch Mới</CardTitle>
          <CardDescription>
            Nhập các thông tin cơ bản để BondAI giúp bạn lên lịch trình và tìm địa điểm phù hợp nhất.
          </CardDescription>
        </CardHeader>
        <form onSubmit={handleSubmit}>
          <CardContent className="space-y-4">
            {freeLimitHit && (
              <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg flex items-start gap-3">
                <Crown className="h-5 w-5 text-amber-500 flex-shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-amber-800">Đã đạt giới hạn tài khoản Free!</p>
                  <p className="text-sm text-amber-700 mt-0.5">Bạn đã dùng hết 5 kế hoạch miễn phí. Nâng cấp lên gói Pro để tiếp tục.</p>
                  <Button asChild size="sm" className="mt-2 bg-amber-500 hover:bg-amber-600 gap-1">
                    <Link href="/profile?tab=subscription">
                      <Crown className="h-3.5 w-3.5" /> Nâng cấp Pro ngay
                    </Link>
                  </Button>
                </div>
              </div>
            )}

            <div className="space-y-2">
              <Label>Loại ngân sách</Label>
              <div className="flex gap-2">
                <Button 
                  type="button" 
                  variant={budgetType === "total" ? "default" : "outline"} 
                  onClick={() => setBudgetType("total")}
                  className="flex-1"
                >
                  Tổng ngân sách
                </Button>
                <Button 
                  type="button" 
                  variant={budgetType === "per_person" ? "default" : "outline"} 
                  onClick={() => setBudgetType("per_person")}
                  className="flex-1"
                >
                  Ngân sách / người
                </Button>
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="budget">
                {budgetType === "total" ? "Tổng ngân sách (VNĐ)" : "Ngân sách mỗi người (VNĐ)"}
              </Label>
              <Input 
                id="budget" 
                name="budget" 
                placeholder={budgetType === "total" ? "VD: 50.000.000 hoặc 50tr" : "VD: 500.000 hoặc 500k"} 
                required 
                value={formData.budget}
                onChange={handleChange}
              />
            </div>
            
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="pax">Số lượng người tham gia</Label>
                <Input 
                  id="pax" 
                  name="pax" 
                  type="number" 
                  placeholder="VD: 20" 
                  min="1"
                  max="10000"
                  required 
                  value={formData.pax}
                  onChange={handleChange}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="duration">Thời gian đi (Số ngày)</Label>
                <Input 
                  id="duration" 
                  name="duration" 
                  type="number" 
                  placeholder="VD: 1, 2, 3..." 
                  min="1"
                  required 
                  value={formData.duration}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="location">Khu vực / Tỉnh thành</Label>
              <Input 
                id="location" 
                name="location" 
                placeholder="VD: Quận 1, TP.HCM hoặc Vũng Tàu" 
                required 
                value={formData.location}
                onChange={handleChange}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="requirements">Yêu cầu đặc biệt (Không bắt buộc)</Label>
              <Input 
                id="requirements" 
                name="requirements" 
                placeholder="VD: Có 2 người ăn chay, cần xuất hóa đơn VAT, có loa kéo..." 
                value={formData.requirements}
                onChange={handleChange}
              />
            </div>

            {favorites.length > 0 && (
              <div className="space-y-2 pt-2">
                <Label className="text-sm font-medium text-gray-500">Đề xuất từ Danh sách Yêu thích của bạn</Label>
                <div className="flex gap-2 flex-wrap">
                  {favorites.map((fav, i) => (
                    <Button 
                      key={i} 
                      type="button" 
                      variant="outline" 
                      size="sm" 
                      onClick={() => appendFavoriteToRequirements(fav.name)}
                      className="text-xs bg-red-50 text-red-600 border-red-200 hover:bg-red-100 hover:text-red-700"
                    >
                      <Heart className="h-3 w-3 mr-1 fill-current" /> {fav.name}
                    </Button>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
          <CardFooter>
            <Button className="w-full h-12 text-lg font-medium" type="submit" disabled={loading}>
              {loading ? (
                <>
                  <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                  Đang thiết kế đề xuất...
                </>
              ) : (
                "Tạo Kế Hoạch"
              )}
            </Button>
          </CardFooter>
        </form>
      </Card>
    </div>
  )
}
