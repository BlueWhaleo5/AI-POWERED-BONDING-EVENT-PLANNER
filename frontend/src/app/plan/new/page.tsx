"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Sparkles, Loader2 } from "lucide-react"

export default function NewPlanPage() {
  const router = useRouter()
  const [loading, setLoading] = useState(false)
  const [formData, setFormData] = useState({
    budget: "",
    pax: "",
    duration: "1",
    location: "",
    requirements: ""
  })

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    
    try {
      // Import api dynamically or at top. We'll import at top.
      const { generateProposal } = await import("@/lib/api")
      
      const inputMatrix = {
        budget_total: parseFloat(formData.budget) || 0,
        team_size: parseInt(formData.pax) || 0,
        duration_days: parseInt(formData.duration) || 1,
        city: formData.location || "Ho Chi Minh City",
        objectives: ["Gắn kết đội ngũ"], // Default objective
        soft_requirements: formData.requirements
      }

      const data = await generateProposal(inputMatrix)
      // data should contain { id: "..." }
      if (data && data.id) {
        router.push(`/plan/draft?id=${data.id}`)
      } else {
        alert("Failed to generate plan.")
        setLoading(false)
      }
    } catch (err) {
      console.error(err)
      alert("Error generating plan.")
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
            <span className="font-semibold text-primary">AI Generator</span>
          </div>
          <CardTitle className="text-2xl font-bold">Tạo Kế Hoạch Mới</CardTitle>
          <CardDescription>
            Nhập các thông tin cơ bản để AI của BondAI giúp bạn lên lịch trình và tìm địa điểm phù hợp nhất.
          </CardDescription>
        </CardHeader>
        <form onSubmit={handleSubmit}>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="budget">Ngân sách tổng (VNĐ) hoặc Ngân sách/người</Label>
              <Input 
                id="budget" 
                name="budget" 
                placeholder="VD: 50.000.000 hoặc 500k/người" 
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
          </CardContent>
          <CardFooter>
            <Button className="w-full h-12 text-lg font-medium" type="submit" disabled={loading}>
              {loading ? (
                <>
                  <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                  AI đang lên kế hoạch...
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
