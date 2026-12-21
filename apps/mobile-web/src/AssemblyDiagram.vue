<script setup lang="ts">
import { useId } from 'vue'

const id = useId()
</script>

<template>
  <svg aria-hidden="true" viewBox="0 0 222 208" fill="none" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <linearGradient :id="id + '-steel'">
        <stop stop-color="#3263cc"/><stop offset=".24" stop-color="#8ecbff"/>
        <stop offset=".57" stop-color="#3874d4"/><stop offset="1" stop-color="#143d9b"/>
      </linearGradient>
      <linearGradient :id="id + '-plate'" x2=".8" y2=".75">
        <stop stop-color="#d9f3ff"/><stop offset="1" stop-color="#4b91ed"/>
      </linearGradient>
      <g :id="id + '-flange'" stroke="#b2e3ff" stroke-linejoin="round">
        <path d="M43 0v14a68 30 0 0 0 136 0V0" :fill="`url(#${id}-steel)`"/>
        <ellipse cx="111" rx="68" ry="30" :fill="`url(#${id}-plate)`"/>
        <ellipse cx="111" rx="36" ry="16" fill="#153e92"/>
        <path d="M79 7q32-18 64 0Q111 26 79 7" fill="#467fe3"/>
        <ellipse v-for="i in 8" :key="i" :cx="111+53*Math.cos(i*Math.PI/4)" :cy="23*Math.sin(i*Math.PI/4)" rx="4.6" ry="2.2" fill="#2050b1"/>
        <path d="M48 12q63 44 126 0" opacity=".6"/>
      </g>
    </defs>
    <g stroke="#8dcaff" stroke-width=".8" opacity=".78">
      <path d="M9 161l188-88M25 105l185 83M9 73l175-66M98 195l110-50M32 52v121m158-119v120" stroke-dasharray="4 4"/>
      <path d="M22 88h12m-6-6v12m159-71h12m-6-6v12M45 187h12m-6-6v12"/>
      <ellipse cx="111" cy="158" rx="87" ry="38"/>
      <ellipse cx="111" cy="158" rx="78" ry="34" stroke-dasharray="2 4"/>
    </g>
    <use :href="'#' + id + '-flange'" y="136"/>
    <path d="M58 47v89m106-89v89M74 60v92m74-92v92M111 70v89" stroke="#c7edff" stroke-dasharray="3 4"/>
    <g stroke="#b9ebff">
      <path d="M76 88v16a35 15 0 0 0 70 0V88" :fill="`url(#${id}-steel)`"/>
      <ellipse cx="111" cy="88" rx="35" ry="15" :fill="`url(#${id}-plate)`"/>
      <ellipse cx="111" cy="88" rx="22" ry="9" fill="#245bc8"/>
      <use :href="'#' + id + '-flange'" y="43"/>
      <path d="M83 31v10a28 12 0 0 0 56 0V31" :fill="`url(#${id}-steel)`"/>
      <ellipse cx="111" cy="31" rx="28" ry="12" :fill="`url(#${id}-plate)`"/>
      <ellipse cx="111" cy="31" rx="18" ry="8" fill="#17409b"/>
      <path d="M111 3v35m-9-7h18" stroke-dasharray="3 2"/>
      <path d="M155 99l30-14h25M53 148l-31 14H5"/>
      <circle cx="155" cy="99" r="2" fill="white"/><circle cx="53" cy="148" r="2" fill="white"/>
    </g>
  </svg>
</template>
