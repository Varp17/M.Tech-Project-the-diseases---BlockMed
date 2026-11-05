import React from 'react'
import { Sparkles } from 'lucide-react'

export default function PhenotypesView({ unsupervised }) {
  if (!unsupervised) return null
  return (
    <section className="section-card" aria-label="Unsupervised Phenotypes Section">
      <div className="section-header">
        <div className="section-title">
          <Sparkles size={18} color="var(--google-amber)" />
          <span>Unsupervised Disease Phenotype Discovery (Vectorized K-Means)</span>
        </div>
        <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
          Latent Subtypes • {unsupervised.n_clusters} Clusters • Inertia: {unsupervised.inertia}
        </span>
      </div>

      <div className="panel-body">
        <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginBottom: '14px' }}>
          Vectorized K-Means groups unlabeled patient feature tensors into latent pathological phenotypes without manual annotation, revealing hidden sub-cohorts and scanner variances:
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '14px' }}>
          {unsupervised.phenotype_catalog?.map((cl) => (
            <div
              key={cl.cluster_id}
              style={{
                padding: '14px 16px',
                borderRadius: '10px',
                background: 'var(--bg-page)',
                border: '1px solid var(--border-light)'
              }}
            >
              <div style={{ fontWeight: 700, fontSize: '0.84rem', color: 'var(--text-primary)', marginBottom: '6px' }}>
                {cl.name}
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
                <span>Cohort: {cl.patient_count} patients</span>
                <span className="font-mono" style={{ color: 'var(--google-blue)', fontWeight: 700 }}>
                  {cl.percentage}% of Registry
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

