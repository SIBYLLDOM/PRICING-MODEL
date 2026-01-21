from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import uvicorn
from search_competitors import run_pricing_logic

app = FastAPI(title="Meril L1 Pricing API", description="API for calculating L1 bid recommendations based on competitor data")

class PricingRequest(BaseModel):
    meril_code: str
    department: str
    quantity: int

class Competitor(BaseModel):
    company_name: str
    unit_price: float

class MarketAnalysis(BaseModel):
    raw_min: float
    raw_max: float
    effective_low: float
    effective_high: float

class Recommendation(BaseModel):
    unit_price: float
    quantity: int
    total_amount: float

class PricingResponse(BaseModel):
    metadata: dict
    market_analysis: MarketAnalysis
    recommendation: Recommendation
    top_competitors: List[Competitor]

@app.get("/")
async def root():
    return {"message": "Meril L1 Pricing API is running"}

@app.post("/predict", response_model=PricingResponse)
async def predict(request: PricingRequest):
    result = run_pricing_logic(request.meril_code, request.department, request.quantity)
    
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
        
    return result

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
