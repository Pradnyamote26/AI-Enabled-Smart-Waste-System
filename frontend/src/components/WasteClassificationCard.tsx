import React from 'react';
import {
  Leaf,
  Package,
  FileText,
  Wrench,
  Wine,
  AlertTriangle,
  HelpCircle,
  Sparkles,
  CheckCircle2,
  ShieldAlert,
  Recycle,
  RefreshCw,
  Eye,
  Edit3,
} from 'lucide-react';

export const WASTE_CATEGORY_OPTIONS = [
  { value: 'ORGANIC', label: 'Organic Waste' },
  { value: 'PLASTIC', label: 'Plastic Waste' },
  { value: 'PAPER', label: 'Paper Waste' },
  { value: 'METAL', label: 'Metal Waste' },
  { value: 'GLASS', label: 'Glass Waste' },
  { value: 'HAZARDOUS', label: 'Hazardous Waste' },
  { value: 'UNKNOWN', label: 'Unknown / Mixed Waste' },
] as const;

const LOCAL_SEGREGATION_FALLBACK: Record<
  string,
  {
    display_name: string;
    recommended_bin: string;
    disposal_method: string;
    instructions: string;
    safety_warnings: string[];
  }
> = {
  ORGANIC: {
    display_name: 'Organic Waste',
    recommended_bin: 'Wet Waste (Green Bin)',
    disposal_method: 'Composting / Biomethanation',
    instructions: 'Keep food scraps and garden waste separate from dry recyclables and plastic bags.',
    safety_warnings: [],
  },
  PLASTIC: {
    display_name: 'Plastic Waste',
    recommended_bin: 'Dry Recyclable Waste (Blue Bin)',
    disposal_method: 'Plastic Recycling / Material Recovery Facility',
    instructions: 'Clean and dry recyclable plastic containers before disposal.',
    safety_warnings: [],
  },
  PAPER: {
    display_name: 'Paper Waste',
    recommended_bin: 'Dry Waste (Blue Bin)',
    disposal_method: 'Paper & Cardboard Recycling',
    instructions: 'Keep paper and cardboard clean and dry so fibers remain recyclable.',
    safety_warnings: [],
  },
  METAL: {
    display_name: 'Metal Waste',
    recommended_bin: 'Dry Recyclable Waste (Blue Bin)',
    disposal_method: 'Metal Recycling',
    instructions: 'Separate metal cans and scrap metal objects from general waste.',
    safety_warnings: ['Watch for sharp tin or metal edges when handling.'],
  },
  GLASS: {
    display_name: 'Glass Waste',
    recommended_bin: 'Dry Recyclable Waste (Blue Bin)',
    disposal_method: 'Glass Recycling',
    instructions: 'Handle glass carefully; wrap broken shards in thick paper before disposal.',
    safety_warnings: ['Sharp glass hazard: handle broken glass carefully with protective wrapping.'],
  },
  HAZARDOUS: {
    display_name: 'Hazardous Waste',
    recommended_bin: 'Separate Hazardous Waste Collection (Red / Special Drop-off)',
    disposal_method: 'Authorized Hazardous Waste / E-Waste Protocol',
    instructions: 'Do not mix batteries, chemicals, or medical waste with regular household waste.',
    safety_warnings: [
      'Potential toxic, fire, or biohazard risk. Supervisor verification and special handling required.',
    ],
  },
  UNKNOWN: {
    display_name: 'Unknown / Mixed Waste',
    recommended_bin: 'Manual Verification / Mixed Sorting Station',
    disposal_method: 'Manual Verification & Multi-Stream Sorting',
    instructions: 'Separate dry recyclables from wet waste where safely possible; manual inspection recommended.',
    safety_warnings: ['Manual verification recommended for mixed or unclear waste.'],
  },
};

function getCategoryVisuals(category: string) {
  switch (category) {
    case 'ORGANIC':
      return {
        label: 'Organic Waste',
        icon: Leaf,
        bg: '#dcfce7',
        border: '#86efac',
        color: '#14532d',
        bar: '#16a34a',
      };
    case 'PLASTIC':
      return {
        label: 'Plastic Waste',
        icon: Package,
        bg: '#dbeafe',
        border: '#93c5fd',
        color: '#1e3a8a',
        bar: '#2563eb',
      };
    case 'PAPER':
      return {
        label: 'Paper Waste',
        icon: FileText,
        bg: '#fef3c7',
        border: '#fcd34d',
        color: '#78350f',
        bar: '#d97706',
      };
    case 'METAL':
      return {
        label: 'Metal Waste',
        icon: Wrench,
        bg: '#e2e8f0',
        border: '#cbd5e1',
        color: '#1e293b',
        bar: '#475569',
      };
    case 'GLASS':
      return {
        label: 'Glass Waste',
        icon: Wine,
        bg: '#cffafe',
        border: '#67e8f9',
        color: '#164e63',
        bar: '#0891b2',
      };
    case 'HAZARDOUS':
      return {
        label: 'Hazardous Waste',
        icon: ShieldAlert,
        bg: '#fee2e2',
        border: '#fca5a5',
        color: '#7f1d1d',
        bar: '#dc2626',
      };
    default:
      return {
        label: 'Unknown / Mixed Waste',
        icon: HelpCircle,
        bg: '#fef9c3',
        border: '#fde047',
        color: '#713f12',
        bar: '#ca8a04',
      };
  }
}

interface WasteClassificationCardProps {
  analysis: any | null;
  isAnalyzing?: boolean;
  errorMsg?: string | null;
  citizenCorrectedCategory?: string;
  onCitizenCategoryChange?: (newCategory: string) => void;
  allowCorrection?: boolean;
  onRetryUpload?: () => void;
  title?: string;
}

export const WasteClassificationCard: React.FC<WasteClassificationCardProps> = ({
  analysis,
  isAnalyzing = false,
  errorMsg = null,
  citizenCorrectedCategory = '',
  onCitizenCategoryChange,
  allowCorrection = false,
  onRetryUpload,
  title = 'EcoVision AI Waste Analysis',
}) => {
  if (isAnalyzing) {
    return (
      <div className="ai-card ai-card-loading" role="status" aria-live="polite">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          <div className="ai-spinner-badge">
            <RefreshCw size={20} className="animate-spin" />
          </div>
          <div>
            <div style={{ fontWeight: 700, color: 'var(--forest-900)', fontSize: '0.95rem' }}>
              Analyzing Waste Image with EcoVision AI...
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
              Running MobileNetV3 classification, image quality checks, and segregation guidance.
            </div>
          </div>
        </div>
        <div className="ai-shimmer-bar" style={{ marginTop: '0.85rem' }} />
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="alert-box alert-danger" style={{ marginTop: '0.85rem', textAlign: 'left' }}>
        <AlertTriangle size={20} style={{ flexShrink: 0 }} />
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 700, fontSize: '0.88rem' }}>Image Classification Issue</div>
          <div style={{ fontSize: '0.82rem', marginTop: '0.15rem' }}>{errorMsg}</div>
        </div>
      </div>
    );
  }

  if (!analysis) return null;

  const res = analysis.result || analysis;
  const aiCategory = res.primary_category || 'UNKNOWN';
  const effectiveCategory = citizenCorrectedCategory || res.effective_category || aiCategory;
  const isCorrected = Boolean(
    (citizenCorrectedCategory && citizenCorrectedCategory !== aiCategory) ||
      res.citizen_corrected
  );
  const correctedCat = citizenCorrectedCategory || res.citizen_corrected_category || '';

  const visuals = getCategoryVisuals(effectiveCategory);
  const aiVisuals = getCategoryVisuals(aiCategory);
  const CategoryIcon = visuals.icon;

  const confidencePct = Math.round(((analysis.confidence ?? res.confidence ?? 0) as number) * 100);
  const quality = res.quality || {};
  const qualityIssues: string[] = Array.isArray(quality.quality_issues) ? quality.quality_issues : [];
  const hasPoorQuality =
    Boolean(quality.too_dark || quality.too_bright || quality.blurry || quality.is_uniform_or_blank) ||
    qualityIssues.length > 0;

  const needsHumanReview =
    analysis.status === 'NEEDS_HUMAN_REVIEW' ||
    res.needs_human_review === true ||
    effectiveCategory === 'HAZARDOUS' ||
    effectiveCategory === 'UNKNOWN';

  const segregationGuide =
    isCorrected && LOCAL_SEGREGATION_FALLBACK[effectiveCategory]
      ? LOCAL_SEGREGATION_FALLBACK[effectiveCategory]
      : res.segregation_guide || LOCAL_SEGREGATION_FALLBACK[effectiveCategory] || LOCAL_SEGREGATION_FALLBACK.UNKNOWN;

  const safetyWarnings: string[] = Array.from(
    new Set([
      ...(Array.isArray(res.safety_warnings) ? res.safety_warnings : []),
      ...(Array.isArray(segregationGuide?.safety_warnings) ? segregationGuide.safety_warnings : []),
    ])
  ).filter(Boolean);

  const probsEntries = Object.entries(res.category_probabilities || {})
    .map(([k, v]) => [k, Number(v) || 0] as [string, number])
    .sort((a, b) => b[1] - a[1]);

  const inferenceSource = analysis.inference_source || res.inference_source || 'LOCAL_MOBILENETV3';
  const sourceLabel =
    inferenceSource === 'HYBRID_LOCAL_AND_GEMINI'
      ? 'MobileNetV3 + Gemini Vision'
      : inferenceSource === 'GEMINI_VISION_SECONDARY'
      ? 'Gemini Vision Fallback'
      : inferenceSource === 'LOCAL_WITH_HUMAN_REVIEW_FALLBACK'
      ? 'MobileNetV3-Small (Human Review Fallback)'
      : inferenceSource === 'HEURISTIC_FALLBACK'
      ? 'Fallback Heuristic (Model Inactive)'
      : 'MobileNetV3-Small';

  return (
    <div className="ai-card" data-testid="ai-classification-card">
      {/* Header Row */}
      <div className="ai-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Sparkles size={16} color="#15803d" />
          <span style={{ fontWeight: 800, fontSize: '0.92rem', color: 'var(--forest-900)' }}>{title}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
          <span className="ai-source-pill">{sourceLabel}</span>
          {needsHumanReview ? (
            <span className="ai-review-pill ai-review-pill-warn">
              <Eye size={12} /> Human Review Recommended
            </span>
          ) : (
            <span className="ai-review-pill ai-review-pill-ok">
              <CheckCircle2 size={12} /> AI Verified
            </span>
          )}
        </div>
      </div>

      {/* Image Quality Alert */}
      {hasPoorQuality && (
        <div className="ai-quality-alert" role="alert">
          <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: '2px' }} />
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 700, fontSize: '0.84rem' }}>
              Poor Photo Quality Detected — Please Upload Another Clearer Image
            </div>
            <ul style={{ margin: '0.25rem 0 0 1.1rem', fontSize: '0.78rem' }}>
              {qualityIssues.length > 0 ? (
                qualityIssues.map((issue, idx) => <li key={idx}>{issue}</li>)
              ) : (
                <li>Photo lighting or focus is suboptimal; clearer framing improves waste detection.</li>
              )}
            </ul>
            {onRetryUpload && (
              <button
                type="button"
                onClick={onRetryUpload}
                className="btn btn-sm btn-outline"
                style={{ marginTop: '0.5rem', background: '#ffffff', fontSize: '0.75rem' }}
              >
                Upload Another Photo
              </button>
            )}
          </div>
        </div>
      )}

      {/* Primary Result Summary */}
      <div className="ai-summary-grid">
        <div
          className="ai-category-box"
          style={{ background: visuals.bg, borderColor: visuals.border, color: visuals.color }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
            <div className="ai-category-icon" style={{ background: '#ffffff', color: visuals.color }}>
              <CategoryIcon size={22} />
            </div>
            <div>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, textTransform: 'uppercase', opacity: 0.85 }}>
                {isCorrected ? 'Selected Waste Category (Citizen Corrected)' : 'AI-Detected Waste Category'}
              </div>
              <div style={{ fontSize: '1.15rem', fontWeight: 800, lineHeight: 1.2 }}>{visuals.label}</div>
              {isCorrected && (
                <div style={{ fontSize: '0.74rem', marginTop: '0.2rem', fontWeight: 600 }}>
                  Original AI Prediction: {aiVisuals.label} ({confidencePct}%)
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="ai-confidence-box">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
            <span style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase' }}>
              AI Confidence
            </span>
            <span
              style={{
                fontSize: '1.25rem',
                fontWeight: 800,
                color: confidencePct >= 65 ? '#15803d' : confidencePct >= 40 ? '#b45309' : '#b91c1c',
              }}
            >
              {confidencePct}%
            </span>
          </div>
          <div className="ai-progress-track" style={{ marginTop: '0.4rem' }}>
            <div
              className="ai-progress-fill"
              style={{
                width: `${Math.max(4, Math.min(100, confidencePct))}%`,
                background: confidencePct >= 65 ? '#16a34a' : confidencePct >= 40 ? '#d97706' : '#dc2626',
              }}
            />
          </div>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
            {res.fill_level_percentage !== null && res.fill_level_percentage !== undefined
              ? `Est. Bin Load: ${res.fill_level_percentage}% (${res.fill_state || 'ASSESSED'})`
              : `Priority Triage: ${res.recommended_priority || 'MEDIUM'}`}
          </div>
        </div>
      </div>

      {/* AI Explanation */}
      {(res.explanation || res.analysis_notes) && (
        <div className="ai-explanation-box">
          <strong>AI Assessment:</strong> {res.explanation || res.analysis_notes}
          {res.gemini_fallback?.detected_items?.length > 0 && (
            <div style={{ marginTop: '0.25rem', fontSize: '0.76rem', color: 'var(--text-muted)' }}>
              <strong>Detected items:</strong> {res.gemini_fallback.detected_items.join(', ')}
            </div>
          )}
        </div>
      )}

      {/* Human Review Notice */}
      {needsHumanReview && res.human_review_reason && (
        <div className="ai-human-review-note">
          <Eye size={15} style={{ flexShrink: 0, marginTop: '1px' }} />
          <span>{res.human_review_reason}</span>
        </div>
      )}

      {/* Probability Breakdown Bars */}
      <div style={{ marginTop: '0.9rem' }}>
        <div style={{ fontSize: '0.74rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase', marginBottom: '0.45rem' }}>
          {res.gemini_fallback?.used
            ? 'Hybrid AI Material Probability Breakdown (Gemini Vision)'
            : 'Category Probability Breakdown'}
        </div>
        {probsEntries.length > 0 ? (
          <div className="ai-prob-list">
            {probsEntries.map(([cls, prob]) => {
              const pct = Math.round(prob * 100);
              const clsVis = getCategoryVisuals(cls);
              return (
                <div key={cls} className="ai-prob-row">
                  <span className="ai-prob-label">{cls}</span>
                  <div className="ai-progress-track">
                    <div
                      className="ai-progress-fill"
                      style={{ width: `${pct}%`, background: clsVis.bar }}
                    />
                  </div>
                  <span className="ai-prob-pct">{pct}%</span>
                </div>
              );
            })}
          </div>
        ) : (
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '6px', padding: '0.55rem 0.7rem' }}>
            {res.probabilities_unavailable_reason ||
              'Per-class probability scores are withheld because this image requires manual review or shows mixed materials.'}
          </div>
        )}
      </div>

      {/* Segregation & Disposal Guidance */}
      {segregationGuide && (
        <div className="ai-segregation-box">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 800, fontSize: '0.84rem', color: 'var(--forest-900)', marginBottom: '0.45rem' }}>
            <Recycle size={16} color="#15803d" />
            Waste Segregation & Disposal Guidance
          </div>
          <div className="ai-segregation-meta">
            <div>
              <span className="ai-meta-label">Recommended Bin</span>
              <div className="ai-meta-value">{segregationGuide.recommended_bin}</div>
            </div>
            <div>
              <span className="ai-meta-label">Disposal Method</span>
              <div className="ai-meta-value">{segregationGuide.disposal_method}</div>
            </div>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-main)', margin: '0.5rem 0 0', lineHeight: 1.45 }}>
            {segregationGuide.instructions}
          </p>
        </div>
      )}

      {/* Safety Warnings */}
      {safetyWarnings.length > 0 && (
        <div className="ai-safety-box">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 700, fontSize: '0.8rem', marginBottom: '0.25rem' }}>
            <ShieldAlert size={15} /> Safety & Handling Warnings
          </div>
          <ul style={{ margin: '0 0 0 1.1rem', fontSize: '0.78rem', lineHeight: 1.4 }}>
            {safetyWarnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Citizen Correction Dropdown */}
      {allowCorrection && onCitizenCategoryChange && (
        <div className="ai-correction-box">
          <label
            htmlFor="citizen-waste-correction-select"
            style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', fontWeight: 700, color: 'var(--forest-900)', marginBottom: '0.35rem' }}
          >
            <Edit3 size={14} /> Does this look wrong? Correct the Waste Category (Optional)
          </label>
          <select
            id="citizen-waste-correction-select"
            className="form-select"
            value={correctedCat || aiCategory}
            onChange={(e) => onCitizenCategoryChange(e.target.value)}
            style={{ fontSize: '0.84rem', fontWeight: 600 }}
          >
            {WASTE_CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
                {opt.value === aiCategory ? ' (AI Prediction)' : ''}
              </option>
            ))}
          </select>
          <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', marginTop: '0.3rem' }}>
            Both the original AI prediction and your correction are saved to improve municipal sorting and future model accuracy.
          </div>
        </div>
      )}
    </div>
  );
};
