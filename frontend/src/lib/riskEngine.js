// e:\Vanguard\frontend\src\lib\riskEngine.js

/**
 * Ordered risk severity levels from lowest to highest.
 * @type {readonly ['low', 'medium', 'high', 'critical']}
 */
export const RISK_LEVELS = ['low', 'medium', 'high', 'critical'];

const BASE_RISK_SCORES = {
  ThreatActor: 70,
  Vulnerability: 50,
  IPAddress: 30,
  Asset: 20,
  LogEntry: 10,
};

/**
 * Calculate risk scores (0–100), severity levels, and contributing factors for each graph node.
 * @param {{ nodes?: Array<object>, links?: Array<object> }} [graphData]
 * @returns {Map<string, { score: number, level: string, factors: string[] }>}
 */
export function calculateRiskScores(graphData) {
  const { nodes = [], links = [] } = graphData || {};
  const riskMap = new Map();

  // Pre-compute node types and adjacency list for O(1) lookups
  const nodeTypeMap = new Map();
  nodes.forEach(node => {
    nodeTypeMap.set(node.id, node.label || node.type);
  });

  const adjacencyList = new Map();
  nodes.forEach(node => adjacencyList.set(node.id, []));

  links.forEach(link => {
    // link source/target could be string IDs or object references
    const sourceId = typeof link.source === 'object' ? link.source.id : link.source;
    const targetId = typeof link.target === 'object' ? link.target.id : link.target;

    if (adjacencyList.has(sourceId)) {
      adjacencyList.get(sourceId).push(targetId);
    }
    if (adjacencyList.has(targetId)) {
      adjacencyList.get(targetId).push(sourceId);
    }
  });

  nodes.forEach(node => {
    let score = 0;
    const factors = [];
    const nodeType = node.label || node.type;

    // Base score by node label/type
    if (nodeType && BASE_RISK_SCORES[nodeType] !== undefined) {
      const base = BASE_RISK_SCORES[nodeType];
      score += base;
      factors.push(`Base risk for ${nodeType}: +${base}`);
    } else {
      score += 10;
    }

    const connectedNodes = adjacencyList.get(node.id) || [];
    let threatActorCount = 0;
    let vulnCount = 0;

    connectedNodes.forEach(neighborId => {
      const type = nodeTypeMap.get(neighborId);
      if (type === 'ThreatActor') threatActorCount++;
      if (type === 'Vulnerability') vulnCount++;
    });

    if (threatActorCount > 0) {
      score += threatActorCount * 10;
      factors.push(`Connected to ${threatActorCount} ThreatActor(s): +${threatActorCount * 10}`);
    }

    if (vulnCount > 0) {
      score += vulnCount * 8;
      factors.push(`Connected to ${vulnCount} Vulnerability(ies): +${vulnCount * 8}`);
    }

    const degree = connectedNodes.length;
    if (degree > 0) {
      score += degree * 5;
      factors.push(`Direct connections (${degree}): +${degree * 5}`);
    }

    const name = (node.name || '').toLowerCase();
    if (name.includes('apt') || name.includes('lazarus') || name.includes('bear') || name.includes('spider')) {
      score += 15;
      factors.push('Contains known threat group keywords: +15');
    }

    const severity = (node.properties?.severity || node.severity || '').toLowerCase();
    if (severity === 'critical' || severity === 'high') {
      score += 10;
      factors.push(`Severity is ${severity}: +10`);
    }

    // Cap at 100
    score = Math.min(100, Math.max(0, score));

    let level = 'low';
    if (score >= 80) level = 'critical';
    else if (score >= 60) level = 'high';
    else if (score >= 40) level = 'medium';

    riskMap.set(node.id, {
      score,
      level,
      factors
    });
  });

  return riskMap;
}

/**
 * Return the hex color associated with a numeric risk score.
 * @param {number} score
 * @returns {string}
 */
export function getScoreColor(score) {
  if (score >= 80) return '#ef4444'; // red
  if (score >= 60) return '#f97316'; // orange
  if (score >= 40) return '#eab308'; // yellow
  return '#22c55e'; // green
}

/**
 * Return the uppercase severity label for a numeric risk score.
 * @param {number} score
 * @returns {'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'}
 */
export function getScoreLabel(score) {
  if (score >= 80) return 'CRITICAL';
  if (score >= 60) return 'HIGH';
  if (score >= 40) return 'MEDIUM';
  return 'LOW';
}

