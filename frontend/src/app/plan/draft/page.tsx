"use client"

import { useState, useEffect, Suspense } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sparkles, Download, Save, Share2, Loader2, Users, BedDouble, Bus } from "lucide-react"
import { getProposal, exportProposalUrl, createShareLink, getVotes, allocateProposal, updateProposal } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import Link from "next/link"

export default function DraftPlanPage() {
  return (
    <Suspense fallback={<div>Loading...</div>}>
      <DraftPlanContent />
    </Suspense>
  )
}

function DraftPlanContent() {
  const searchParams = useSearchParams()
  const router = useRouter()
  const proposalId = searchParams.get("id")
  const [proposal, setProposal] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [votesData, setVotesData] = useState<any>({ votes: [], total_responses: 0 })
  const [shareUrl, setShareUrl] = useState("")
  const [allocating, setAllocating] = useState(false)
  const [allocationResult, setAllocationResult] = useState<any>(null)
  const [isEditing, setIsEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const { toast } = useToast()

  useEffect(() => {
    if (!proposalId) {
      router.push("/plan/new")
      return
    }

    let isPolling = true;

    const poll = async () => {
      if (!isPolling) return;
      try {
        const data = await getProposal(proposalId)
        if (data.status === "done") {
          setProposal(data.content)
          setLoading(false)
        } else if (data.status === "failed") {
          setError("Tạo kế hoạch thất bại (AI generation failed). Vui lòng thử lại.")
          setLoading(false)
        } else {
          // Poll again in 3 seconds
          setTimeout(poll, 3000)
        }
      } catch (err) {
        setError("Lỗi khi tải kế hoạch.")
        setLoading(false)
      }
    }
    
    poll()

    const pollVotes = async () => {
      try {
        const vData = await getVotes(proposalId)
        setVotesData(vData)
      } catch (e) {}
      if (isPolling) {
        setTimeout(pollVotes, 5000)
      }
    }
    pollVotes()

    return () => {
      isPolling = false;
    }
  }, [proposalId, router])

  const handleExport = async (format: string) => {
    if (!proposalId) return
    try {
      const blob = await exportProposalUrl(proposalId, format)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `proposal_${proposalId}.${format}`
      a.click()
    } catch (err) {
      alert(`Export to ${format} failed.`)
    }
  }

  const handleShare = async () => {
    if (!proposalId) return
    try {
      const res = await createShareLink(proposalId)
      const link = `${window.location.origin}${res.voting_url}`
      setShareUrl(link)
    } catch (err) {
      alert("Failed to create share link")
    }
  }

  const handleAllocation = async () => {
    if (!proposalId) return
    setAllocating(true)
    try {
      const res = await allocateProposal(proposalId)
      setAllocationResult(res)
    } catch (err: any) {
      alert(err.message)
    } finally {
      setAllocating(false)
    }
  }

  const recalculateBudget = (schedule: any) => {
    let newCatering = 0
    let newActivities = 0
    
    const isCatering = (activityName: string) => {
      const name = (activityName || "").toLowerCase();
      const accented = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq"];
      if (accented.some(kw => name.includes(kw))) {
        return true;
      }
      const words = name.split(/\s+/);
      const unaccented = ["an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"];
      return unaccented.some(kw => words.includes(kw));
    };

    schedule.forEach((day: any) => {
      day.timeline.forEach((item: any) => {
        const cost = Number(item.estimated_cost) || 0
        if (isCatering(item.activity)) {
          newCatering += cost
        } else {
          newActivities += cost
        }
      });
    });

    const newBudget = { 
      ...proposal.budget_breakdown, 
      catering: newCatering, 
      activities: newActivities 
    }
    
    newBudget.total = (newBudget.venue_rental || 0) + newBudget.catering + newBudget.activities + (newBudget.transportation || 0) + (newBudget.contingency || 0)
    return newBudget
  }

  const handleVenueChange = (index: number, field: string, value: any) => {
    const newVenues = [...proposal.recommended_venues]
    newVenues[index] = { ...newVenues[index], [field]: value }
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const addVenue = () => {
    const newVenues = [
      ...proposal.recommended_venues,
      {
        venue_id: `new-venue-${Date.now()}`,
        venue_name: "",
        why_recommended: "",
        estimated_cost: 0,
        highlights: []
      }
    ]
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const removeVenue = (index: number) => {
    const newVenues = proposal.recommended_venues.filter((_: any, idx: number) => idx !== index)
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const handleTimelineChange = (dayIndex: number, itemIndex: number, field: string, value: any) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      const newTimeline = day.timeline.map((item: any, iIdx: number) => {
        if (iIdx !== itemIndex) return item
        return { ...item, [field]: value }
      })
      return { ...day, timeline: newTimeline }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const addTimelineItem = (dayIndex: number) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      return {
        ...day,
        timeline: [
          ...day.timeline,
          {
            time: "12:00",
            activity: "",
            venue_name: "",
            duration_minutes: 60,
            estimated_cost: 0
          }
        ]
      }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const removeTimelineItem = (dayIndex: number, itemIndex: number) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      return {
        ...day,
        timeline: day.timeline.filter((_: any, idx: number) => idx !== itemIndex)
      }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const addTimelineDay = () => {
    const nextDayNum = proposal.schedule.length + 1;
    const newSchedule = [
      ...proposal.schedule,
      {
        day: nextDayNum,
        timeline: []
      }
    ]
    setProposal({ ...proposal, schedule: newSchedule })
  }

  const removeTimelineDay = (dayIndex: number) => {
    const newSchedule = proposal.schedule.filter((_: any, idx: number) => idx !== dayIndex)
    // Re-number days
    const renumbered = newSchedule.map((day: any, idx: number) => ({ ...day, day: idx + 1 }))
    const newBudget = recalculateBudget(renumbered)
    setProposal({ ...proposal, schedule: renumbered, budget_breakdown: newBudget })
  }

  const handleChecklistChange = (sectionIdx: number, taskIdx: number, value: string) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      const newTasks = [...section.tasks];
      newTasks[taskIdx] = value;
      return { ...section, tasks: newTasks };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const addChecklistTask = (sectionIdx: number) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      return { ...section, tasks: [...section.tasks, "Công việc mới"] };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const removeChecklistTask = (sectionIdx: number, taskIdx: number) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      return { ...section, tasks: section.tasks.filter((_: any, idx: number) => idx !== taskIdx) };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const handleBudgetChange = (field: string, value: number) => {
    const newBudget = { ...proposal.budget_breakdown, [field]: Number(value) || 0 }
    // Recalculate total safely
    newBudget.total = (Number(newBudget.venue_rental) || 0) + 
                      (Number(newBudget.catering) || 0) + 
                      (Number(newBudget.activities) || 0) + 
                      (Number(newBudget.transportation) || 0) + 
                      (Number(newBudget.contingency) || 0)
    setProposal({ ...proposal, budget_breakdown: newBudget })
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      await updateProposal(proposalId as string, proposal)
      setIsEditing(false)
      toast({
        title: "Thành công",
        description: "Đã lưu thay đổi kế hoạch.",
      })
    } catch (err: any) {
      toast({
        title: "Lỗi",
        description: err.message || "Không thể lưu kế hoạch.",
        variant: "destructive"
      })
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="container mx-auto py-24 px-4 flex flex-col items-center justify-center">
        <Loader2 className="h-12 w-12 text-primary animate-spin mb-4" />
        <h2 className="text-2xl font-semibold">AI Đang Lên Kế Hoạch...</h2>
        <p className="text-gray-500">Quá trình này có thể mất đến 1 phút để tổng hợp dữ liệu</p>
      </div>
    )
  }

  if (error || !proposal) {
    return (
      <div className="container mx-auto py-24 px-4 text-center">
        <h2 className="text-2xl font-bold text-red-500 mb-2">Lỗi</h2>
        <p>{error || "Không tìm thấy kế hoạch"}</p>
      </div>
    )
  }

  return (
    <div className="container mx-auto py-8 px-4">
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-8 gap-4">
        <div>
          <div className="flex items-center gap-2 mb-2">
            <Sparkles className="h-5 w-5 text-primary" />
            <span className="font-semibold text-primary">Bản thảo từ AI</span>
          </div>
          {isEditing ? (
            <Input className="text-3xl font-bold h-12 w-[400px]" value={proposal.title} onChange={(e) => setProposal({...proposal, title: e.target.value})} />
          ) : (
            <h1 className="text-3xl font-bold">{proposal.title}</h1>
          )}
        </div>
        <div className="flex gap-2">
          {isEditing ? (
            <>
              <Button variant="outline" onClick={() => setIsEditing(false)}>Hủy</Button>
              <Button onClick={handleSave} disabled={saving}>
                {saving ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Save className="w-4 h-4 mr-2" />} Lưu
              </Button>
            </>
          ) : (
            <Button variant="outline" onClick={() => setIsEditing(true)}>Chỉnh sửa</Button>
          )}
          <Button onClick={handleShare} className="bg-green-600 hover:bg-green-700 text-white"><Share2 className="w-4 h-4 mr-2" /> Lấy Link Vote</Button>
          <Button onClick={() => handleExport("pdf")} variant="outline"><Download className="w-4 h-4 mr-2" /> Xuất PDF</Button>
        </div>
      </div>

      <div className="bg-white dark:bg-slate-950 border rounded-xl shadow-sm">
        <Tabs defaultValue="venues" className="w-full">
          <div className="border-b px-4 py-2 bg-slate-50 dark:bg-slate-900 rounded-t-xl">
            <TabsList className="bg-transparent">
              <TabsTrigger value="venues" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">Địa điểm</TabsTrigger>
              <TabsTrigger value="timeline" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">Lịch trình</TabsTrigger>
              <TabsTrigger value="budget" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">Ngân sách</TabsTrigger>
              <TabsTrigger value="checklist" className="data-[state=active]:bg-white data-[state=active]:shadow-sm">Checklist</TabsTrigger>
              <TabsTrigger value="votes" className="data-[state=active]:bg-white data-[state=active]:shadow-sm bg-blue-100 text-primary font-semibold ml-4">
                <Users className="w-4 h-4 mr-2" /> Bình chọn & RSVP
              </TabsTrigger>
            </TabsList>
          </div>

          <div className="p-4">
            {/* VENUES */}
            <TabsContent value="venues" className="mt-0 outline-none">
              <div className="rounded-md border">
                <Table>
                  <TableHeader className="bg-slate-50 dark:bg-slate-900">
                    <TableRow>
                      <TableHead className="w-[250px]">Tên địa điểm</TableHead>
                      <TableHead>Lý do đề xuất</TableHead>
                      <TableHead className="w-[150px]">Chi phí (VNĐ)</TableHead>
                      <TableHead>Điểm nổi bật</TableHead>
                      {isEditing && <TableHead className="w-[100px] text-center">Hành động</TableHead>}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {proposal.recommended_venues.map((venue: any, idx: number) => (
                      <TableRow key={idx}>
                        <TableCell>
                          {isEditing ? (
                            <Input value={venue.venue_name} onChange={(e) => handleVenueChange(idx, 'venue_name', e.target.value)} />
                          ) : (
                            <Link href={`/venue/${venue.venue_id}`} target="_blank" className="text-primary hover:underline font-medium">
                              {venue.venue_name}
                            </Link>
                          )}
                        </TableCell>
                        <TableCell>{isEditing ? <Input value={venue.why_recommended} onChange={(e) => handleVenueChange(idx, 'why_recommended', e.target.value)} /> : venue.why_recommended}</TableCell>
                        <TableCell>{isEditing ? <Input type="number" value={venue.estimated_cost} onChange={(e) => handleVenueChange(idx, 'estimated_cost', Number(e.target.value))} /> : venue.estimated_cost?.toLocaleString()}</TableCell>
                        <TableCell>{isEditing ? <Input value={venue.highlights.join(", ")} onChange={(e) => handleVenueChange(idx, 'highlights', e.target.value.split(", "))} /> : venue.highlights.join(", ")}</TableCell>
                        {isEditing && (
                          <TableCell className="text-center">
                            <Button variant="destructive" size="sm" onClick={() => removeVenue(idx)}>Xóa</Button>
                          </TableCell>
                        )}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              {isEditing && (
                <div className="mt-4">
                  <Button variant="outline" onClick={addVenue}>+ Thêm địa điểm đề xuất</Button>
                </div>
              )}
            </TabsContent>

            {/* TIMELINE */}
            <TabsContent value="timeline" className="mt-0 outline-none">
              {proposal.schedule.map((day: any, dIdx: number) => (
                <div key={dIdx} className="mb-8">
                  <div className="flex items-center justify-between mb-4">
                    <h3 className="font-semibold text-lg text-primary">Ngày {day.day}</h3>
                    {isEditing && (
                      <Button variant="destructive" size="sm" onClick={() => removeTimelineDay(dIdx)}>Xóa Ngày</Button>
                    )}
                  </div>
                  <div className="rounded-md border">
                    <Table>
                      <TableHeader className="bg-slate-50 dark:bg-slate-900">
                        <TableRow>
                          <TableHead className="w-[120px]">Thời gian</TableHead>
                          <TableHead>Hoạt động</TableHead>
                          <TableHead>Địa điểm</TableHead>
                          <TableHead className="w-[120px]">Thời lượng</TableHead>
                          <TableHead className="w-[150px]">Chi phí (VNĐ)</TableHead>
                          {isEditing && <TableHead className="w-[100px] text-center">Hành động</TableHead>}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {day.timeline.map((item: any, iIdx: number) => (
                          <TableRow key={iIdx}>
                            <TableCell>{isEditing ? <Input value={item.time} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'time', e.target.value)} /> : item.time}</TableCell>
                            <TableCell>{isEditing ? <Input value={item.activity} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'activity', e.target.value)} /> : item.activity}</TableCell>
                            <TableCell>
                              {isEditing ? (
                                <Input value={item.venue_name || ""} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'venue_name', e.target.value)} />
                              ) : (
                                (() => {
                                  const matchingVenue = proposal.recommended_venues.find((v: any) => v.venue_name === item.venue_name);
                                  return matchingVenue ? (
                                    <Link href={`/venue/${matchingVenue.venue_id}`} target="_blank" className="text-primary hover:underline font-medium">
                                      {item.venue_name}
                                    </Link>
                                  ) : (
                                    item.venue_name || "-"
                                  );
                                })()
                              )}
                            </TableCell>
                            <TableCell>{isEditing ? <Input type="number" value={item.duration_minutes} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'duration_minutes', Number(e.target.value))} /> : `${item.duration_minutes} phút`}</TableCell>
                            <TableCell>{isEditing ? <Input type="number" value={item.estimated_cost} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'estimated_cost', Number(e.target.value))} /> : item.estimated_cost?.toLocaleString()}</TableCell>
                            {isEditing && (
                              <TableCell className="text-center">
                                <Button variant="destructive" size="sm" onClick={() => removeTimelineItem(dIdx, iIdx)}>Xóa</Button>
                              </TableCell>
                            )}
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                  {isEditing && (
                    <div className="mt-4">
                      <Button variant="outline" onClick={() => addTimelineItem(dIdx)}>+ Thêm hoạt động</Button>
                    </div>
                  )}
                </div>
              ))}
              {isEditing && (
                <div className="mt-4 border-t pt-4">
                  <Button onClick={addTimelineDay}>+ Thêm Ngày Mới</Button>
                </div>
              )}
            </TabsContent>

            {/* BUDGET */}
            <TabsContent value="budget" className="mt-0 outline-none">
              <div className="rounded-md border max-w-2xl">
                <Table>
                  <TableHeader className="bg-slate-50 dark:bg-slate-900">
                    <TableRow>
                      <TableHead>Hạng mục</TableHead>
                      <TableHead className="w-[200px] text-right">Thành tiền (VNĐ)</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    <TableRow><TableCell>Chi phí thuê địa điểm</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.venue_rental} onChange={(e) => handleBudgetChange('venue_rental', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.venue_rental?.toLocaleString()}</span>}</TableCell></TableRow>
                    <TableRow><TableCell>Ăn uống</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.catering} onChange={(e) => handleBudgetChange('catering', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.catering?.toLocaleString()}</span>}</TableCell></TableRow>
                    <TableRow><TableCell>Hoạt động</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.activities} onChange={(e) => handleBudgetChange('activities', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.activities?.toLocaleString()}</span>}</TableCell></TableRow>
                    <TableRow><TableCell>Di chuyển</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.transportation} onChange={(e) => handleBudgetChange('transportation', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.transportation?.toLocaleString()}</span>}</TableCell></TableRow>
                    <TableRow><TableCell>Dự phòng</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.contingency} onChange={(e) => handleBudgetChange('contingency', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.contingency?.toLocaleString()}</span>}</TableCell></TableRow>
                    <TableRow className="bg-blue-50 dark:bg-blue-900/20"><TableCell className="font-bold text-primary">Tổng cộng</TableCell><TableCell className="text-right font-bold text-primary">{proposal.budget_breakdown.total.toLocaleString()}</TableCell></TableRow>
                  </TableBody>
                </Table>
              </div>
            </TabsContent>

            {/* CHECKLIST */}
            <TabsContent value="checklist" className="mt-0 outline-none">
               <div className="rounded-md border">
                <Table>
                  <TableHeader className="bg-slate-50 dark:bg-slate-900">
                    <TableRow>
                      <TableHead className="w-[200px]">Thời gian</TableHead>
                      <TableHead>Đầu việc cần làm</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {proposal.checklist.map((section: any, idx: number) => (
                      <TableRow key={idx}>
                        <TableCell className="font-medium align-top pt-4">{section.timeframe}</TableCell>
                        <TableCell>
                          <ul className="space-y-2 py-2">
                            {section.tasks.map((task: string, tIdx: number) => (
                              <li key={tIdx} className="flex items-center gap-2">
                                <input type="checkbox" className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary" disabled={isEditing} />
                                {isEditing ? (
                                  <>
                                    <Input value={task} className="border-transparent hover:border-input focus:border-input bg-transparent h-8" onChange={(e) => handleChecklistChange(idx, tIdx, e.target.value)} />
                                    <Button variant="destructive" size="sm" onClick={() => removeChecklistTask(idx, tIdx)}>Xóa</Button>
                                  </>
                                ) : (
                                  <span className="flex-1 px-3 py-1.5 text-sm">{task}</span>
                                )}
                              </li>
                            ))}
                          </ul>
                          {isEditing && (
                            <div className="mt-2">
                              <Button variant="outline" size="sm" onClick={() => addChecklistTask(idx)}>+ Thêm công việc</Button>
                            </div>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </TabsContent>

            {/* VOTES & RSVP */}
            <TabsContent value="votes" className="mt-0 outline-none">
              <div className="mb-6 space-y-4">
                {isEditing && (
                  <div className="p-4 bg-white border rounded-lg mb-4 shadow-sm">
                     <h3 className="font-bold text-sm mb-2 text-primary">Thiết lập Bảng Size Áo (Dành cho HR)</h3>
                     <p className="text-xs text-gray-500 mb-2">Nhập đường dẫn URL tới hình ảnh bảng size áo của công ty bạn để nhân viên tham khảo khi bình chọn.</p>
                     <Input 
                        placeholder="Ví dụ: https://example.com/size-chart.jpg"
                        value={proposal.tshirt_chart || ""}
                        onChange={(e) => setProposal({...proposal, tshirt_chart: e.target.value})}
                     />
                  </div>
                )}
                {shareUrl && (
                  <div className="p-4 bg-green-50 border border-green-200 rounded-lg">
                    <p className="text-sm text-green-800 font-medium mb-2">Link Bình Chọn Dành Cho Nhân Viên:</p>
                    <div className="flex gap-2">
                      <Input value={shareUrl} readOnly className="bg-white" />
                      <Button onClick={() => navigator.clipboard.writeText(shareUrl)}>Copy</Button>
                    </div>
                  </div>
                )}
                <div className="flex justify-between items-center bg-slate-50 p-4 rounded-lg border">
                  <div>
                    <h3 className="font-bold text-lg">Tổng số người phản hồi</h3>
                    <p className="text-3xl font-bold text-primary">{votesData.total_responses}</p>
                  </div>
                  <Button onClick={handleAllocation} disabled={allocating || votesData.total_responses === 0}>
                    {allocating ? <Loader2 className="w-4 h-4 mr-2 animate-spin"/> : <Sparkles className="w-4 h-4 mr-2"/>}
                    AI Xếp Phòng & Xếp Xe
                  </Button>
                </div>
              </div>

              {allocationResult && (
                <div className="mb-8 space-y-6">
                  <div className="bg-blue-50 border border-blue-200 p-4 rounded-lg">
                    <h3 className="font-bold text-lg text-primary flex items-center mb-2"><Sparkles className="w-5 h-5 mr-2"/> Kết Quả Xếp Chỗ Từ AI</h3>
                    <p className="text-sm text-gray-700">{allocationResult.summary}</p>
                  </div>

                  <div className="grid md:grid-cols-2 gap-6">
                    {/* Rooms */}
                    <div>
                      <h4 className="font-bold flex items-center mb-4"><BedDouble className="w-4 h-4 mr-2 text-primary"/> Danh sách Khách sạn</h4>
                      <div className="space-y-3">
                        {allocationResult.rooms?.map((room: any, idx: number) => (
                          <div key={idx} className="p-3 border rounded-lg bg-white shadow-sm">
                            <div className="flex justify-between border-b pb-2 mb-2">
                              <span className="font-semibold">{room.room_name}</span>
                              <span className="text-sm text-gray-500">{room.type}</span>
                            </div>
                            <ul className="text-sm space-y-1">
                              {room.occupants?.map((occ: string, i: number) => <li key={i}>• {occ}</li>)}
                            </ul>
                          </div>
                        ))}
                      </div>
                    </div>

                    {/* Buses */}
                    <div>
                      <h4 className="font-bold flex items-center mb-4"><Bus className="w-4 h-4 mr-2 text-primary"/> Danh sách Xe Bus</h4>
                      <div className="space-y-3">
                        {allocationResult.buses?.map((bus: any, idx: number) => (
                          <div key={idx} className="p-3 border rounded-lg bg-white shadow-sm">
                            <div className="flex justify-between border-b pb-2 mb-2">
                              <span className="font-semibold">{bus.bus_name}</span>
                              <span className="text-sm text-gray-500">{bus.type}</span>
                            </div>
                            <ul className="text-sm space-y-1">
                              {bus.occupants?.map((occ: string, i: number) => <li key={i}>• {occ}</li>)}
                            </ul>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              <div className="rounded-md border">
                <Table>
                  <TableHeader className="bg-slate-50 dark:bg-slate-900">
                    <TableRow>
                      <TableHead>Họ Tên</TableHead>
                      <TableHead>Tham gia</TableHead>
                      <TableHead>Giới tính</TableHead>
                      <TableHead>Địa điểm đã chọn</TableHead>
                      <TableHead>Ngày đã chọn</TableHead>
                      <TableHead>Yêu cầu đặc biệt</TableHead>
                      <TableHead>Size Áo</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {votesData.votes?.length > 0 ? votesData.votes.map((v: any, idx: number) => {
                      let venueName = proposal.recommended_venues.find((rv: any) => rv.venue_id === v.venue_id)?.venue_name;
                      if (!venueName && v.feedback && v.feedback.includes("[Đã chọn địa điểm tuỳ chỉnh:")) {
                        const match = v.feedback.match(/\[Đã chọn địa điểm tuỳ chỉnh:\s(.*?)\]/);
                        if (match) venueName = match[1];
                      }
                      venueName = venueName || "Chưa chọn";
                      
                      return (
                        <TableRow key={idx}>
                          <TableCell className="font-medium">{v.voter_name}</TableCell>
                          <TableCell>
                            {v.is_attending ? <span className="text-green-600 font-bold">Có</span> : <span className="text-red-500 font-bold">Không</span>}
                          </TableCell>
                          <TableCell>{v.gender || "-"}</TableCell>
                          <TableCell>{venueName}</TableCell>
                          <TableCell>{v.voted_date || "-"}</TableCell>
                          <TableCell>{v.dietary_restrictions || "-"}</TableCell>
                          <TableCell>{v.shirt_size || "-"}</TableCell>
                        </TableRow>
                      )
                    }) : (
                      <TableRow>
                        <TableCell colSpan={7} className="text-center py-8 text-gray-500">Chưa có ai phản hồi. Hãy tạo link chia sẻ!</TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </div>
            </TabsContent>
          </div>
        </Tabs>
      </div>
    </div>
  )
}
